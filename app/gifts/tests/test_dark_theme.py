"""Dark theme: its fonts, its accents, and claim secrecy on the owner's list."""

import re
from pathlib import Path

from django.test import Client, TestCase
from django.utils import timezone

from gifts.models import Item
from gifts.tests.harness import PASSWORD, two_people

_STATIC = Path(__file__).resolve().parents[1] / "static" / "gifts"
_CSS = _STATIC / "app.css"
_JS = _STATIC / "app.js"
_BASE = Path(__file__).resolve().parents[1] / "templates" / "gifts" / "base.html"
_FONTS = "family=Hanken+Grotesk:wght@400..700&family=Instrument+Sans:wght@400..700"


class DarkThemeCssTests(TestCase):
    def test_fonts_and_bar_color_match_in_boot_script_and_app_js(self) -> None:
        for source in (_BASE.read_text(), _JS.read_text()):
            self.assertIn('dark: "#0B0C10"', source)
            self.assertIn(_FONTS, source)
        self.assertIn("--canvas: #0b0c10;", _CSS.read_text())

    def test_every_accent_is_its_own_color_and_matches_its_swatch(self) -> None:
        css = _CSS.read_text()
        dark = css.split('html[data-theme="dark"] {', 1)[1].split("}", 1)[0]
        seen = set()
        for accent in ("coral", "terracotta", "forest", "indigo", "slate"):
            with self.subTest(accent=accent):
                rule = re.search(
                    rf'html\[data-theme="dark"\]\[data-accent="{accent}"\] {{ --accent: (#\w+);',
                    css,
                )
                self.assertIsNotNone(rule)
                self.assertIn(f"--swatch-{accent}: {rule[1]};", dark)
                seen.add(rule[1])
        self.assertEqual(len(seen), 5)


class DarkClaimSecrecyTests(TestCase):
    def test_only_the_shopper_gets_the_hooks_the_claimed_glow_uses(self) -> None:
        ada, bea = two_people()
        now = timezone.now()
        Item.objects.create(
            owner=ada,
            added_by=ada,
            name="Kettle",
            created_at=now,
            reaction="liked",
            reacted_at=now,
            claimed_by=bea,
            claimed_at=now,
        )
        pages = {}
        for username, path in (("ada", "/my-list/"), ("bea", "/their-list/")):
            client = Client()
            client.login(username=username, password=PASSWORD)
            pages[username] = client.get(path).content.decode()
        for hook in ("data-claim", "claimed-chip"):
            with self.subTest(hook=hook):
                self.assertNotIn(hook, pages["ada"])
                self.assertIn(hook, pages["bea"])
