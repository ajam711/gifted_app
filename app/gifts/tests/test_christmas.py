"""Christmas theme: picker, boot, readable colors, artwork and claim secrecy.

Wrapping paper, ribbon and bow mean "claimed", so they are drawn only from
the shopper's own claim and must never appear on the list owner's pages.
"""

import re
from pathlib import Path

from django.contrib.staticfiles import finders
from django.test import Client, SimpleTestCase, TestCase
from django.utils import timezone

from gifts.models import Item
from gifts.tests.harness import PASSWORD, two_people

_GIFTS = Path(__file__).resolve().parents[1]
_CSS = _GIFTS / "static" / "gifts" / "app.css"
_JS = _GIFTS / "static" / "gifts" / "app.js"
_BASE = _GIFTS / "templates" / "gifts" / "base.html"
_THEME = 'html[data-theme="christmas"]'
_FONTS = "family=Cabin:wght@400..700&family=Yeseva+One"
_ACCENTS = ("terracotta", "forest", "indigo", "slate")
_CREAM_INK = "#fffaf0"


def _paints(css: str, selector: str) -> dict[str, str]:
    body = css.split(f"\n{selector} {{", 1)[1].split("}", 1)[0]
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


class ChristmasStyleTests(SimpleTestCase):
    def test_boot_and_script_know_the_theme_and_its_fonts(self) -> None:
        for source in (_BASE.read_text(), _JS.read_text()):
            self.assertIn('christmas: "#0D2A21"', source)
            self.assertIn(_FONTS, source)

    def test_text_is_readable_on_every_ground_and_paper(self) -> None:
        css = _CSS.read_text()
        base = _paints(css, _THEME)
        for ink, paper in (
            ("ink", "pine"),
            ("muted", "pine"),
            ("muted", "pine-deep"),
            ("gold", "pine-deep"),
            ("accent-ink", "gold"),
            ("error", "pine"),
            ("on-snow", "snow"),
            ("on-snow", "snow-shade"),
            ("on-snow-muted", "snow"),
        ):
            with self.subTest(ink=ink, paper=paper):
                self.assertGreaterEqual(_contrast(base[ink], base[paper]), 4.5)
        papers = [base] + [_paints(css, f'{_THEME}[data-accent="{a}"]') for a in _ACCENTS]
        for paint in papers:
            with self.subTest(paper=paint["wrap"]):
                self.assertGreaterEqual(_contrast(_CREAM_INK, paint["wrap"]), 4.5)
                self.assertGreaterEqual(_contrast(paint["wrap"], base["snow"]), 4.5)
                self.assertGreaterEqual(_contrast(paint["wrap"], paint["wrap-soft"]), 4.5)

    def test_quiet_buttons_keep_dark_words_outside_the_cards(self) -> None:
        # They are snow-colored, and the ink outside a card is cream.
        self.assertIn(
            f"{_THEME} .button-quiet {{ color: var(--on-snow); }}", _CSS.read_text()
        )

    def test_artwork_is_served_by_the_app(self) -> None:
        art = set(re.findall(r'url\("(christmas/[^"]+)"\)', _CSS.read_text()))
        self.assertEqual(len(art), 7)
        for file in art:
            with self.subTest(file=file):
                self.assertIsNotNone(finders.find(f"gifts/{file}"))

    def test_lights_only_glow_when_motion_is_welcome(self) -> None:
        css = _CSS.read_text()
        self.assertEqual(css.count("animation: christmas-glow"), 1)
        before = css.split("animation: christmas-glow")[0]
        self.assertTrue(
            before.rstrip().endswith(
                "@media (prefers-reduced-motion: no-preference) {\n"
                f"  {_THEME}::after {{"
            )
        )

    def test_paper_and_bow_are_drawn_only_from_claim_markup(self) -> None:
        rules = re.findall(r"([^{}]+)\{([^{}]*)\}", _CSS.read_text())
        for art, owner in (
            ("christmas/paper.svg", f'{_THEME} .item[data-claim="yours"]'),
            ("christmas/bow.svg", f"{_THEME} .claim-mark"),
        ):
            selectors = [s.split("*/")[-1].strip() for s, body in rules if art in body]
            with self.subTest(art=art):
                self.assertEqual(selectors, [owner])


class ChristmasPageTests(TestCase):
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

    def test_settings_offers_christmas_and_keeps_the_default(self) -> None:
        body = self.owner.get("/settings/").content.decode()
        self.assertIn(
            '<button type="button" class="theme-option" data-theme-option="christmas" aria-pressed="false">Christmas</button>',
            body,
        )
        self.assertIn('data-theme="postmark"', body)

    def test_shopper_wraps_and_unwraps(self) -> None:
        body = self.shopper.get("/their-list/").content.decode()
        self.assertIn('<span data-show-in="christmas">Wrap it</span>', body)
        self.shopper.post(f"/their-list/{self.item.id}/claim/")
        body = self.shopper.get("/their-list/").content.decode()
        self.assertIn('<span data-show-in="christmas">Wrapped by you</span>', body)
        self.assertIn('<span data-show-in="christmas">Unwrap</span>', body)

    def test_owner_page_is_identical_before_and_after_a_claim(self) -> None:
        before = self._owner_page()
        self.shopper.post(f"/their-list/{self.item.id}/claim/")
        self.item.refresh_from_db()
        self.assertEqual(self.item.claimed_by_id, self.bea.id)
        self.assertEqual(self._owner_page(), before)
        for word in ("claim-mark", "data-claim", "Wrap", "wrap"):
            self.assertNotIn(word, before)

    def test_empty_lists_have_christmas_wording(self) -> None:
        body = self.shopper.get("/my-list/").content.decode()
        self.assertIn('<span data-hide-in="christmas">Nothing here yet.</span>', body)
        self.assertIn('<span data-show-in="christmas">Nothing under the tree yet.</span>', body)
