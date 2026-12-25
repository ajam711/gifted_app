"""The app icon follows the theme: title mark, tab, and home screen."""

import json
import re
import struct
from pathlib import Path

from django.test import Client, TestCase

from gifts.app_icons import COLOR_COOKIE, DEFAULT_ICON, ICON_SETS, THEME_COOKIE
from gifts.tests.harness import PASSWORD, two_people

_GIFTS = Path(__file__).resolve().parents[1]
_STATIC = _GIFTS / "static" / "gifts"
_ICONS = _STATIC / "icons"
# Themes whose mark is a picture. Swallowtail paints its own in _brand_mark.html.
_PICTURE_MARKS = {
    theme: name
    for theme, name in ICON_SETS.items()
    if not theme.startswith("swallowtail")
}
_PNG_SIZES = {"apple-touch-icon.png": 180, "icon-192.png": 192, "icon-512.png": 512}


def _links(body: str) -> dict[str, str]:
    return dict(re.findall(r'<link rel="(icon|apple-touch-icon)" href="([^"]+)"', body))


class IconFileTests(TestCase):
    def test_every_set_has_every_file(self) -> None:
        self.assertEqual({p.name for p in _ICONS.iterdir()}, set(ICON_SETS.values()))
        for name in ICON_SETS.values():
            for file in ("favicon.svg", *_PNG_SIZES):
                with self.subTest(set=name, file=file):
                    self.assertTrue((_ICONS / name / file).is_file())
        for name in _PICTURE_MARKS.values():
            with self.subTest(set=name, file="mark.svg"):
                self.assertTrue((_ICONS / name / "mark.svg").is_file())

    def test_home_screen_pngs_are_square_and_have_no_transparency(self) -> None:
        # A see-through edge is what left a border around the old icon.
        for name in ICON_SETS.values():
            for file, size in _PNG_SIZES.items():
                with self.subTest(set=name, file=file):
                    data = (_ICONS / name / file).read_bytes()
                    width, height, _depth, color_type = struct.unpack(">IIBB", data[16:26])
                    self.assertEqual((width, height), (size, size))
                    self.assertIn(color_type, (2, 3))  # RGB or palette, no alpha channel
                    self.assertNotIn(b"tRNS", data)


class IconFollowsThemeTests(TestCase):
    def setUp(self) -> None:
        two_people()
        self.client = Client()
        self.client.login(username="ada", password=PASSWORD)

    def test_page_and_manifest_use_the_cookie_theme(self) -> None:
        for key, name in ICON_SETS.items():
            theme, _, color = key.partition("-")
            with self.subTest(theme=theme, color=color):
                self.client.cookies[THEME_COOKIE] = theme
                self.client.cookies[COLOR_COOKIE] = color or "teal"
                links = _links(self.client.get("/settings/").content.decode())
                self.assertEqual(links["icon"], f"/static/gifts/icons/{name}/favicon.svg")
                self.assertEqual(
                    links["apple-touch-icon"], f"/static/gifts/icons/{name}/apple-touch-icon.png"
                )
                manifest = self.client.get("/manifest.webmanifest")
                self.assertEqual(manifest["Vary"], "Cookie")
                icons = json.loads(manifest.content)["icons"]
                self.assertTrue(all(f"/icons/{name}/" in icon["src"] for icon in icons))
                self.assertEqual({icon["purpose"] for icon in icons}, {"any", "maskable"})

    def test_removed_or_unknown_colors_use_the_default(self) -> None:
        self.client.cookies[THEME_COOKIE] = "swallowtail"
        for color in ("oxblood", "plum", "beige"):
            with self.subTest(color=color):
                self.client.cookies[COLOR_COOKIE] = color
                links = _links(self.client.get("/").content.decode())
                self.assertIn(ICON_SETS[DEFAULT_ICON], links["icon"])
                manifest = self.client.get("/manifest.webmanifest")
                for icon in json.loads(manifest.content)["icons"]:
                    self.assertIn(f"/icons/{ICON_SETS[DEFAULT_ICON]}/", icon["src"])

    def test_missing_or_unknown_theme_uses_the_default(self) -> None:
        default = ICON_SETS[DEFAULT_ICON]
        for value in (None, "", "nope", "tactile", "../../etc"):
            with self.subTest(value=value):
                self.client.cookies.pop(THEME_COOKIE, None)
                if value is not None:
                    self.client.cookies[THEME_COOKIE] = value
                self.assertIn(default, _links(self.client.get("/").content.decode())["icon"])

    def test_signed_in_pages_carry_every_theme_for_switching(self) -> None:
        body = self.client.get("/settings/").content.decode()
        found = re.search(r'<script id="app-icons" type="application/json">(.*?)</script>', body)
        self.assertEqual(set(json.loads(found.group(1))), set(ICON_SETS))

    def test_logged_out_pages_use_the_default_whatever_the_cookie(self) -> None:
        logged_out = Client()
        logged_out.cookies[THEME_COOKIE] = "forge"
        for path in ("/", "/login/"):
            with self.subTest(path=path):
                body = logged_out.get(path).content.decode()
                self.assertIn(ICON_SETS[DEFAULT_ICON], _links(body)["icon"])
                self.assertNotIn('id="app-icons"', body)


class IconWiringTests(TestCase):
    def test_each_theme_has_a_mark_beside_the_title(self) -> None:
        self.assertContains(
            self.client.get("/"),
            '<span class="brand-mark brand-mark-image" data-hide-in="swallowtail" aria-hidden="true"></span>',
        )
        css = (_STATIC / "app.css").read_text()
        self.assertIn(".brand-mark-image { background: var(--mark)", css)
        for theme, name in _PICTURE_MARKS.items():
            with self.subTest(theme=theme):
                block = css.split(f'html[data-theme="{theme}"] {{', 1)[1].split("}", 1)[0]
                self.assertIn(f'--mark: url("icons/{name}/mark.svg");', block)

    def test_js_swaps_icons_and_themes_match(self) -> None:
        js = (_STATIC / "app.js").read_text()
        self.assertEqual(js.count("    setAppIcons();\n"), 2)  # on a new theme, on a new color

        def names(table: str) -> list[str]:
            body = js.split(f"var {table} = {{", 1)[1].split("}", 1)[0]
            return re.findall(r"(\w+): ", body)

        themes = [name for name in names("THEME_COLORS") if name != "swallowtail"]
        colors = [f"swallowtail-{name}" for name in names("SWALLOWTAIL_COLORS")]
        self.assertEqual(set(themes + colors), set(ICON_SETS))

    def test_manifest_is_fetched_with_the_cookie_and_never_cached(self) -> None:
        self.assertContains(
            self.client.get("/"), 'href="/manifest.webmanifest" crossorigin="use-credentials"'
        )
        self.assertNotIn("manifest.webmanifest", (_STATIC / "sw.js").read_text())
