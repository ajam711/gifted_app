"""Secret Note (keepsake), the default theme: boot, contrast, secrecy, and tactile removal."""

import re
from pathlib import Path

from django.test import Client, SimpleTestCase, TestCase
from django.utils import timezone

from gifts.app_icons import DEFAULT_ICON, ICON_SETS, THEME_COOKIE
from gifts.models import Item
from gifts.tests.harness import PASSWORD, two_people

_GIFTS = Path(__file__).resolve().parents[1]
_CSS = _GIFTS / "static" / "gifts" / "app.css"
_JS = _GIFTS / "static" / "gifts" / "app.js"
_BASE = _GIFTS / "templates" / "gifts" / "base.html"


def _contrast(one: str, two: str) -> float:
    def luminance(color: str) -> float:
        channels = (int(color[i : i + 2], 16) / 255 for i in (1, 3, 5))
        red, green, blue = (
            c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
            for c in channels
        )
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue

    dark, light = sorted((luminance(one), luminance(two)))
    return (light + 0.05) / (dark + 0.05)


class SecretNoteDefaultTests(SimpleTestCase):
    def test_boot_and_script_agree_on_secret_note_default(self) -> None:
        base = _BASE.read_text()
        js = _JS.read_text()
        self.assertIn('<html lang="en" data-theme="keepsake"', base)
        self.assertIn('<meta name="theme-color" content="#F2EFE9">', base)
        self.assertIn('if (!colors[theme]) theme = "keepsake";', base)
        self.assertIn('var DEFAULT_THEME = "keepsake";', js)
        self.assertIn('keepsake: "#F2EFE9"', base)
        self.assertIn('keepsake: "#F2EFE9"', js)
        self.assertEqual(DEFAULT_ICON, "keepsake")
        self.assertEqual(ICON_SETS["keepsake"], "secret-note")
        self.assertNotIn("tactile", ICON_SETS)

    def test_secret_note_loads_no_external_fonts(self) -> None:
        base = _BASE.read_text()
        js = _JS.read_text()
        base_fonts = base.split("var fonts = {", 1)[1].split("};", 1)[0]
        js_fonts = js.split("var THEME_FONTS = {", 1)[1].split("};", 1)[0]
        self.assertNotIn("keepsake", base_fonts)
        self.assertNotIn("keepsake", js_fonts)

    def test_secret_note_palette_and_accents_meet_contrast(self) -> None:
        css = _CSS.read_text()
        block = css.split(':root,\nhtml[data-theme="keepsake"] {\n', 1)[1].split("}", 1)[0]
        tokens = dict(re.findall(r"--([\w-]+): (#[0-9a-f]{6});", block))
        for fg, bg in (
            ("ink", "canvas"),
            ("ink", "surface"),
            ("muted", "canvas"),
            ("muted", "surface"),
            ("accent-ink", "accent"),
            ("accent-soft-ink", "accent-soft"),
            ("seal", "seal-soft"),
            ("seal", "surface"),
            ("error", "error-tint"),
        ):
            with self.subTest(fg=fg, bg=bg):
                self.assertGreaterEqual(_contrast(tokens[fg], tokens[bg]), 4.5)

        for accent in ("coral", "indigo", "terracotta", "forest", "slate"):
            ablock = css.split(f'html[data-theme="keepsake"][data-accent="{accent}"] {{\n', 1)[1].split("}", 1)[0]
            atoks = dict(re.findall(r"--([\w-]+): (#[0-9a-f]{6});", ablock))
            with self.subTest(accent=accent):
                self.assertGreaterEqual(_contrast(atoks["accent-ink"], atoks["accent"]), 4.5)
                self.assertGreaterEqual(_contrast(atoks["accent-soft-ink"], atoks["accent-soft"]), 4.5)


class SecretNoteBehaviorTests(TestCase):
    def setUp(self) -> None:
        self.ada, self.bea = two_people()
        self.item = Item.objects.create(
            owner=self.ada,
            added_by=self.ada,
            name="Ceramic pour-over kettle",
            reaction="liked",
            reacted_at=timezone.now(),
            created_at=timezone.now(),
        )
        self.owner = Client()
        self.owner.login(username="ada", password=PASSWORD)
        self.shopper = Client()
        self.shopper.login(username="bea", password=PASSWORD)

    def test_removed_tactile_cookie_falls_back_to_secret_note_icon(self) -> None:
        self.owner.cookies[THEME_COOKIE] = "tactile"
        body = self.owner.get("/settings/").content.decode()
        self.assertIn("/static/gifts/icons/secret-note/favicon.svg", body)
        self.assertIn(
            '<button type="button" class="theme-option" data-theme-option="keepsake" aria-pressed="true">Secret Note</button>',
            body,
        )
        self.assertNotIn("Playful Tactile", body)

    def test_wax_seal_claim_never_leaks_to_owner_page(self) -> None:
        def owner_html() -> str:
            body = self.owner.get("/my-list/").content.decode()
            return re.sub(r'name="csrfmiddlewaretoken" value="\w+"', "", body)

        before = owner_html()
        self.shopper.post(f"/their-list/{self.item.id}/claim/")
        shopper_body = self.shopper.get("/their-list/").content.decode()
        self.assertIn('data-claim="yours"', shopper_body)
        self.assertIn('class="claim-mark"', shopper_body)
        self.assertEqual(owner_html(), before)
