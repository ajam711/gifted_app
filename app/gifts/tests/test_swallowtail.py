"""Swallowtail, the default theme: boot, colors, brand mark and claim secrecy.

Its folded ribbon means "claimed", so it is drawn from the shopper's own
claim mark and must never appear on the list owner's pages.
"""

import re
from pathlib import Path

from django.contrib.staticfiles import finders
from django.test import Client, SimpleTestCase, TestCase
from django.utils import timezone

from gifts.app_icons import DEFAULT_ICON
from gifts.models import Item
from gifts.tests.harness import PASSWORD, two_people

_GIFTS = Path(__file__).resolve().parents[1]
_CSS = _GIFTS / "static" / "gifts" / "app.css"
_JS = _GIFTS / "static" / "gifts" / "app.js"
_BASE = _GIFTS / "templates" / "gifts" / "base.html"
_THEME = 'html[data-theme="swallowtail"]'
_COLORS = {"cream": "#F7EEDB", "sky": "#BFDCF3", "teal": "#0F4450"}
_PAINTS = (
    "ground",
    "deep",
    "on-ground",
    "on-ground-muted",
    "g",
    "g-shade",
    "g-tint",
    "on-g",
    "on-g-muted",
    "rib",
    "rib-fold",
    "rib-ink",
    "main",
    "main-ink",
)


def _palette(css: str, selector: str) -> dict[str, str]:
    """The paints set in the first rule for exactly ``selector``."""

    body = css.split(f"\n{selector} {{\n", 1)[1].split("}", 1)[0]
    return dict(re.findall(r"--([\w-]+): (#[0-9a-f]{6});", body))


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


class DefaultThemeTests(SimpleTestCase):
    def test_boot_and_script_agree_on_default_and_colors(self) -> None:
        base = _BASE.read_text()
        js = _JS.read_text()
        self.assertIn('<html lang="en" data-theme="swallowtail"', base)
        self.assertIn('<meta name="theme-color" content="#F7EEDB">', base)
        self.assertIn('if (!colors[theme]) theme = "swallowtail";', base)
        self.assertIn('var DEFAULT_THEME = "swallowtail";', js)
        self.assertEqual(DEFAULT_ICON, "swallowtail-cream")
        self.assertIn('if (!paints[color]) color = "cream";', base)
        self.assertIn('var DEFAULT_COLOR = "cream";', js)
        for name, ground in _COLORS.items():
            with self.subTest(color=name):
                self.assertIn(f'{name}: "{ground}"', base)
                self.assertIn(f'{name}: "{ground}"', js)

    def test_stored_themes_still_win_over_the_default(self) -> None:
        for source in (_BASE.read_text(), _JS.read_text()):
            self.assertIn('swallowtail: "#F7EEDB"', source)
            self.assertIn('keepsake: "#F2EFE9"', source)

    def test_fonts_are_served_by_the_app(self) -> None:
        css = _CSS.read_text()
        fonts = re.findall(r'url\("(fonts/[^"]+)"\)', css)
        self.assertEqual(len(fonts), 4)
        for font in fonts:
            with self.subTest(font=font):
                self.assertIsNotNone(finders.find(f"gifts/{font}"))


class ColorTests(SimpleTestCase):
    def test_every_color_sets_every_paint_with_readable_text(self) -> None:
        css = _CSS.read_text()
        for name, ground in _COLORS.items():
            selector = _THEME if name == "cream" else f'{_THEME}[data-color="{name}"]'
            paints = _palette(css, selector)
            with self.subTest(color=name):
                self.assertEqual(set(paints), set(_PAINTS))
                self.assertEqual(paints["ground"], ground.lower())
            for ink, paper in (
                ("on-ground", "ground"),
                ("on-ground-muted", "ground"),
                ("on-ground-muted", "deep"),
                ("on-g", "g"),
                ("on-g-muted", "g"),
                ("on-g-muted", "g-tint"),
                ("on-g", "g-shade"),
                ("on-ground", "deep"),
                ("rib-ink", "rib"),
                ("main", "ground"),
                ("main-ink", "main"),
            ):
                with self.subTest(color=name, ink=ink, paper=paper):
                    self.assertGreaterEqual(_contrast(paints[ink], paints[paper]), 4.5)


    def test_active_tab_and_card_action_are_readable(self) -> None:
        # Light colors use the main action for both. Deep teal swaps them.
        teal = _palette(_CSS.read_text(), f'{_THEME}[data-color="teal"]')
        self.assertGreaterEqual(_contrast(teal["rib"], teal["deep"]), 4.5)
        self.assertGreaterEqual(_contrast(teal["on-g"], teal["rib"]), 4.5)
        for name in ("cream", "sky"):
            selector = _THEME if name == "cream" else f'{_THEME}[data-color="{name}"]'
            paints = _palette(_CSS.read_text(), selector)
            with self.subTest(color=name):
                self.assertGreaterEqual(_contrast(paints["main"], paints["deep"]), 4.5)
                self.assertGreaterEqual(_contrast(paints["main"], paints["g"]), 4.5)


class SettingsColorTests(TestCase):
    def test_settings_offers_colors_for_swallowtail_and_accents_for_the_rest(
        self,
    ) -> None:
        two_people()
        client = Client()
        client.login(username="ada", password=PASSWORD)
        body = client.get("/settings/").content.decode()
        self.assertIn(
            '<button type="button" class="theme-option" data-theme-option="swallowtail" aria-pressed="true">Swallowtail</button>',
            body,
        )
        for name in _COLORS:
            self.assertIn(f'data-color-option="{name}"', body)
        for gone in ("oxblood", "plum"):
            self.assertNotIn(gone, body.lower())
        self.assertIn(
            'data-show-in="swallowtail" aria-labelledby="color-heading"', body
        )
        self.assertIn(
            'data-hide-in="swallowtail" aria-labelledby="accent-heading"', body
        )


class RibbonSecrecyTests(TestCase):
    def setUp(self) -> None:
        self.ada, self.bea = two_people()
        self.item = Item.objects.create(
            owner=self.ada,
            added_by=self.ada,
            name="Linen apron",
            reaction="liked",
            reacted_at=timezone.now(),
            created_at=timezone.now(),
        )
        self.owner = Client()
        self.owner.login(username="ada", password=PASSWORD)
        self.shopper = Client()
        self.shopper.login(username="bea", password=PASSWORD)

    def _owner_page(self) -> str:
        body = self.owner.get("/my-list/").content.decode()
        return re.sub(r'name="csrfmiddlewaretoken" value="\w+"', "", body)

    def test_owner_page_is_identical_before_and_after_a_claim(self) -> None:
        before = self._owner_page()
        self.shopper.post(f"/their-list/{self.item.id}/claim/")
        self.item.refresh_from_db()
        self.assertEqual(self.item.claimed_by_id, self.bea.id)
        self.assertIn('class="claim-mark"', self.shopper.get("/their-list/").content.decode())
        self.assertEqual(self._owner_page(), before)

    def test_ribbon_is_drawn_only_from_claim_markup(self) -> None:
        css = _CSS.read_text()
        for selector in re.findall(r"([^{}]+)\{[^{}]*var\(--rib-fold\) 50%", css):
            self.assertIn(":is(.claim-mark, .landing-preview .claimed-chip)::before", selector)

    def test_brand_mark_shows_only_in_its_theme(self) -> None:
        for client, path in ((Client(), "/"), (self.owner, "/my-list/")):
            with self.subTest(path=path):
                body = client.get(path).content.decode()
                self.assertEqual(body.count('class="brand-mark"'), 1)
                self.assertIn('class="brand-mark" data-show-in="swallowtail"', body)
