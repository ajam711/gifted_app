"""Gifted loads its own files and nothing from other sites.

The privacy page promises no tracking. Browsers hold Gifted to it through the
Content-Security-Policy, so a change that drops or loosens that rule has to
fail here first. Before you change ``_POLICY``, ask Z.
"""

import re
from html.parser import HTMLParser
from pathlib import Path

from django.contrib.staticfiles import finders
from django.test import Client, SimpleTestCase, TestCase

from gifts.tests.harness import JPEG_FORM_VALUE, PASSWORD, two_people

_STATIC = Path(__file__).resolve().parents[1] / "static" / "gifts"
_POLICY = {
    "default-src 'self'",
    "img-src 'self' data: blob:",
    "object-src 'none'",
    "base-uri 'none'",
    "frame-ancestors 'none'",
    "form-action 'self' https://accounts.google.com",
}
_FONTS = {
    "Alegreya Sans",
    "Cabin",
    "Figtree",
    "Gabarito",
    "Grenze Gotisch",
    "Hanken Grotesk",
    "IBM Plex Mono",
    "IBM Plex Sans",
    "Instrument Sans",
    "Yeseva One",
}


class _Loads(HTMLParser):
    """What a page loads, and anything written inside it that would run."""

    def __init__(self, body: str) -> None:
        super().__init__()
        self.addresses: list[str] = []
        self.inline: list[str] = []
        self.feed(body)

    def handle_starttag(self, tag, attrs):
        found = dict(attrs)
        if tag == "link" or "src" in found:
            self.addresses.append(found.get("href") or found.get("src") or "")
        self.addresses += [found[name] for name in ("srcset", "data-shot") if name in found]
        if tag == "style" or (
            tag == "script" and "src" not in found and found.get("type") != "application/json"
        ):
            self.inline.append(tag)
        self.inline += [name for name in found if name == "style" or name.startswith("on")]


class PageTests(TestCase):
    def setUp(self) -> None:
        ada, _bea = two_people()
        self.client.login(username="ada", password=PASSWORD)
        self.client.post("/my-list/add/", {"name": "Lamp", "photo_data": JPEG_FORM_VALUE})
        self.item = ada.owned_items.get()
        self.pages = [
            (Client(), path) for path in ("/", "/login/", "/privacy/", "/admin/login/")
        ] + [
            (self.client, path)
            for path in (
                "/",
                "/my-list/",
                "/my-list/add/",
                f"/my-list/{self.item.id}/edit/",
                "/their-list/",
                "/their-list/add/",
                "/settings/",
                "/privacy/",
            )
        ]

    def test_every_page_sends_the_whole_rule(self) -> None:
        for client, path in [*self.pages, (Client(), "/sw.js"), (Client(), "/no-such-page/")]:
            with self.subTest(path=path):
                sent = client.get(path)["Content-Security-Policy"]
                self.assertEqual({part.strip() for part in sent.split(";")}, _POLICY)

    def test_a_photo_keeps_its_own_stricter_rule(self) -> None:
        photo = self.client.get(f"/items/{self.item.id}/photo/{self.item.photo_key}.jpg")
        self.assertEqual(photo.status_code, 200)
        self.assertEqual(photo["Content-Security-Policy"], "default-src 'none'")

    def test_pages_load_only_gifteds_files_and_hold_no_scripts_or_styles(self) -> None:
        for client, path in self.pages:
            with self.subTest(path=path):
                page = _Loads(client.get(path).content.decode())
                self.assertGreater(len(page.addresses), 0)
                for address in page.addresses:
                    self.assertRegex(address, r"^(/(?!/)|$)")
                self.assertEqual(page.inline, [])


class StaticFileTests(SimpleTestCase):
    def test_styles_and_scripts_name_no_other_site(self) -> None:
        for file in [*_STATIC.glob("*.css"), *_STATIC.glob("*.js")]:
            if file.name == "htmx.min.js":
                continue
            with self.subTest(file=file.name):
                # The one address allowed is the name of the SVG format.
                text = file.read_text().replace("http://www.w3.org/2000/svg", "")
                found = re.findall(r"""https?://\w[^\s"')]*|["'(]//\w[^\s"')]*|@import.*""", text)
                self.assertEqual(found, [])

    def test_every_font_is_served_by_gifted_with_its_license(self) -> None:
        css = (_STATIC / "app.css").read_text()
        faces = re.findall(r"@font-face \{(.*?)\}", css, re.DOTALL)
        self.assertEqual({re.search(r'font-family: "(.+?)"', face)[1] for face in faces}, _FONTS)
        used = set()
        for face in faces:
            file = re.search(r'src: url\("(fonts/[\w-]+\.woff2)"\) format\("woff2"\);', face)[1]
            used.add(file)
            with self.subTest(file=file):
                self.assertIsNotNone(finders.find(f"gifts/{file}"))
        self.assertEqual(used, {f"fonts/{file.name}" for file in _STATIC.glob("fonts/*.woff2")})
        for font in _FONTS:
            name = "ibm-plex" if font.startswith("IBM Plex") else font.lower().replace(" ", "-")
            with self.subTest(font=font):
                license_text = (_STATIC / "fonts" / f"{name}-OFL.txt").read_text()
                self.assertIn("SIL OPEN FONT LICENSE", license_text.upper())
