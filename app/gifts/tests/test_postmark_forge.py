"""Postmark (the default) and Forge & Seal: picker, boot, CSS, claim secrecy.

The seal (Forge & Seal) and rubber stamp (Postmark) are drawn from the
shopper's own claim mark. It must appear only on the shopper's view of
their own claims, never anywhere on the list owner's pages.
"""

import re
from pathlib import Path

from django.contrib.staticfiles import finders
from django.test import Client, TestCase
from django.utils import timezone

from gifts.app_icons import DEFAULT_ICON, DEFAULT_THEME
from gifts.models import Item
from gifts.tests.harness import PASSWORD, two_people

_STATIC = Path(__file__).resolve().parents[1] / "static" / "gifts"
_CSS = _STATIC / "app.css"
_JS = _STATIC / "app.js"
_BASE = Path(__file__).resolve().parents[1] / "templates" / "gifts" / "base.html"

_FORGE_FONTS = "family=Grenze+Gotisch"
_POSTMARK_FONTS = "family=IBM+Plex"


def _liked(owner, name: str) -> Item:
    return Item.objects.create(
        owner=owner,
        added_by=owner,
        name=name,
        reaction="liked",
        reacted_at=timezone.now(),
        created_at=timezone.now(),
    )


class ThemePickerTests(TestCase):
    def setUp(self) -> None:
        two_people()
        self.client = Client()
        self.client.login(username="ada", password=PASSWORD)

    def test_settings_offers_postmark_and_forge_beside_existing_themes(self) -> None:
        response = self.client.get("/settings/")
        self.assertContains(
            response,
            '<button type="button" class="theme-option" data-theme-option="postmark" aria-pressed="true">Postmark</button>',
        )
        self.assertContains(
            response,
            '<button type="button" class="theme-option" data-theme-option="forge" aria-pressed="false">Forge &amp; Seal</button>',
        )
        for theme in ("keepsake", "swallowtail", "dark", "retro"):
            with self.subTest(theme=theme):
                self.assertContains(response, f'data-theme-option="{theme}"')

    def test_boot_allowlists_and_font_links(self) -> None:
        base = _BASE.read_text()
        js = _JS.read_text()
        for source in (base, js):
            self.assertIn('postmark: "#F4ECD8"', source)
            self.assertIn('forge: "#1B1916"', source)
            self.assertIn(_FORGE_FONTS, source)
            # The default's fonts come from the app, never from Google.
            self.assertNotIn(_POSTMARK_FONTS, source)
        self.assertIn("function loadThemeFonts(theme)", js)
        self.assertIn('link.id = "theme-fonts"', base)

    def test_postmark_is_the_default_everywhere(self) -> None:
        base = _BASE.read_text()
        self.assertIn('<html lang="en" data-theme="postmark"', base)
        self.assertIn('<meta name="theme-color" content="#F4ECD8">', base)
        self.assertIn('if (!colors[theme]) theme = "postmark";', base)
        self.assertIn('var DEFAULT_THEME = "postmark";', _JS.read_text())
        self.assertEqual((DEFAULT_THEME, DEFAULT_ICON), ("postmark", "postmark"))

    def test_only_a_saved_theme_is_saved_again(self) -> None:
        # Someone who never picked a theme must keep following the default.
        self.assertIn("if (storedTheme) persist(theme, accent);", _JS.read_text())

    def test_postmark_fonts_are_served_by_the_app(self) -> None:
        css = _CSS.read_text()
        fonts = re.findall(r'url\("(fonts/ibm-plex-[^"]+)"\)', css)
        self.assertEqual(len(fonts), 6)
        for font in fonts:
            with self.subTest(font=font):
                self.assertIsNotNone(finders.find(f"gifts/{font}"))

    def test_logged_out_pages_never_load_fonts_from_google(self) -> None:
        logged_out = Client()
        for path in ("/", "/login/"):
            with self.subTest(path=path):
                body = logged_out.get(path).content.decode()
                self.assertIn('data-theme="postmark"', body)
                self.assertNotIn("fonts.googleapis.com", body)


class ThemeCssTests(TestCase):
    def test_css_defines_both_palettes(self) -> None:
        css = _CSS.read_text()
        self.assertIn('html[data-theme="postmark"] {', css)
        self.assertIn('html[data-theme="forge"] {', css)
        self.assertIn('"Grenze Gotisch"', css)
        self.assertIn('"Alegreya Sans"', css)
        self.assertIn('"IBM Plex Mono"', css)
        for theme in ("postmark", "forge"):
            for accent in ("coral", "indigo", "terracotta", "forest", "slate"):
                with self.subTest(theme=theme, accent=accent):
                    self.assertIn(f'html[data-theme="{theme}"][data-accent="{accent}"]', css)

    def test_claim_mark_and_theme_wording_hidden_by_default(self) -> None:
        css = _CSS.read_text()
        self.assertIn(".claim-mark { display: none; }", css)
        self.assertIn("[data-show-in] { display: none; }", css)
        self.assertIn('html[data-theme="forge"] .claim-mark {', css)
        self.assertIn('html[data-theme="postmark"] .claim-mark {', css)

    def test_no_rule_strips_borders_from_buttons_inside_folds(self) -> None:
        # Buttons such as "Got it elsewhere" are <summary> elements inside a
        # fold, so a border reset on ".fold summary" cuts their outline.
        css = _CSS.read_text()
        for selectors, declarations in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
            if any(s.strip().endswith(".fold summary") for s in selectors.split(",")):
                self.assertNotIn("border", declarations)

    def test_forge_section_headings_are_large_and_not_in_capitals(self) -> None:
        # Blackletter is hard to read when it is small or set in capitals.
        css = _CSS.read_text()
        rule = re.search(
            r'html\[data-theme="forge"\] '
            r":is\(\.group-title, \.settings-block h2, \.sidebar h2, \.keep h2\) "
            r"\{([^}]*)\}",
            css,
        )
        self.assertIsNotNone(rule)
        self.assertIn("text-transform: none;", rule.group(1))
        size = re.search(r"font-size: ([\d.]+)rem;", rule.group(1))
        self.assertGreaterEqual(float(size.group(1)), 1.4)

    def test_forge_icons_use_contrasting_chip_and_nav_colors(self) -> None:
        css = _CSS.read_text()
        self.assertIn(
            ".chip .icon,\n.nav-link .icon,\n.side-link .icon {\n"
            "  stroke: var(--icon-chip-ink);\n  color: var(--icon-chip-ink);\n}",
            css,
        )
        self.assertIn(
            'html[data-theme="forge"] .nav-link .icon { color: inherit; stroke: currentColor; }',
            css,
        )
        self.assertIn(
            'html[data-theme="forge"] .nav-link.is-active .icon {\n'
            "  background: var(--iron);\n  border-color: var(--brass-light);\n}",
            css,
        )


class ClaimMarkSecrecyTests(TestCase):
    def setUp(self) -> None:
        self.ada, self.bea = two_people()
        self.claimed = _liked(self.ada, "Linen apron")
        self.open = _liked(self.ada, "Hand-thrown mug")
        self.shopper = Client()
        self.shopper.login(username="bea", password=PASSWORD)
        self.shopper.post(f"/their-list/{self.claimed.id}/claim/")
        self.claimed.refresh_from_db()
        self.assertEqual(self.claimed.claimed_by_id, self.bea.id)
        self.owner = Client()
        self.owner.login(username="ada", password=PASSWORD)

    def test_shopper_sees_mark_and_themed_wording_on_own_claim(self) -> None:
        body = self.shopper.get("/their-list/").content.decode()
        self.assertEqual(body.count('class="claim-mark"'), 1)
        self.assertIn('data-claim="yours"', body)
        self.assertIn('<span data-show-in="forge">Sealed by you</span>', body)
        self.assertIn('<span data-show-in="forge">Break seal</span>', body)
        self.assertIn('<span data-show-in="postmark">Mark sent</span>', body)
        self.assertIn('<span data-show-in="forge">Seal it</span>', body)
        self.assertIn('<span data-show-in="postmark">Stamp it</span>', body)
        self.assertIn('<span data-hide-in="forge postmark christmas">Claim gift</span>', body)

    def test_owner_pages_carry_no_mark_or_claim_wording(self) -> None:
        for path in ("/my-list/", "/"):
            with self.subTest(path=path):
                body = self.owner.get(path).content.decode()
                self.assertNotIn("claim-mark", body)
                self.assertNotIn("data-claim", body)
                self.assertNotIn("Sealed by you", body)
                self.assertNotIn("Break seal", body)
                self.assertNotIn("Claimed <br>by you", body)

    def test_postmark_renames_received_to_delivered_for_owner(self) -> None:
        self.owner.post(f"/my-list/{self.open.id}/receive/", {"received_from": ""})
        body = self.owner.get("/my-list/").content.decode()
        self.assertIn(
            '<span data-hide-in="postmark">Received</span><span data-show-in="postmark">Delivered</span> (1)',
            body,
        )
