"""Signed-in settings, logged-out chrome, and theme-aware icon CSS."""

import re
from pathlib import Path

from django.test import Client, TestCase

from gifts.tests.harness import PASSWORD, two_people

_CSS = Path(__file__).resolve().parents[1] / "static" / "gifts" / "app.css"


def _block(css: str, selector: str) -> str:
    """Body of the rule whose whole selector list is exactly ``selector``."""

    match = re.search(r"(?<!,)\n" + re.escape(selector) + r" \{\n(.*?)\n\}", "\n" + css, re.DOTALL)
    if not match:
        raise AssertionError(f"missing CSS rule for {selector}")
    return match.group(1)
_JS = Path(__file__).resolve().parents[1] / "static" / "gifts" / "app.js"
_ICON = Path(__file__).resolve().parents[1] / "templates" / "gifts" / "_icon.html"
_BASE = Path(__file__).resolve().parents[1] / "templates" / "gifts" / "base.html"


class SettingsPageTests(TestCase):
    def setUp(self) -> None:
        two_people()
        self.client = Client()

    def test_settings_redirects_logged_out_visitors_to_login(self) -> None:
        response = self.client.get("/settings/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])

    def test_settings_renders_theme_and_accent_when_signed_in(self) -> None:
        self.client.login(username="ada", password=PASSWORD)
        response = self.client.get("/settings/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Settings")
        self.assertContains(response, "Theme")
        self.assertContains(response, "Accent")
        self.assertContains(response, "Playful Tactile")
        self.assertContains(response, 'data-theme-option="tactile"')
        self.assertContains(response, 'data-theme-option="dark"')
        self.assertContains(
            response,
            '<button type="button" class="theme-option" data-theme-option="retro" aria-pressed="false">Retro</button>',
        )
        self.assertEqual(response.content.decode().count("data-theme-option="), 6)
        self.assertNotContains(response, "Warm Editorial Stationery")
        self.assertNotContains(response, "Clean &amp; modern")
        self.assertNotContains(response, "Warm &amp; cozy")
        self.assertNotContains(response, "Minimal &amp; high-contrast")
        self.assertNotContains(response, 'data-theme-option="editorial"')
        self.assertNotContains(response, 'data-theme-option="clean"')
        self.assertNotContains(response, 'data-theme-option="warm"')
        self.assertNotContains(response, 'data-theme-option="contrast"')
        self.assertContains(response, 'data-accent-option="coral"')
        self.assertContains(response, 'data-accent-option="indigo"')
        self.assertContains(response, 'data-accent-option="terracotta"')
        self.assertContains(response, 'data-accent-option="forest"')
        self.assertContains(response, 'data-accent-option="slate"')
        self.assertContains(response, "Live preview")
        self.assertContains(response, 'class="chip"')
        self.assertContains(response, "gifted-theme")
        self.assertContains(response, "data-signed-in")


class LoggedOutChromeTests(TestCase):
    def test_landing_hides_drawer_menu_and_theme_boot(self) -> None:
        response = Client().get("/")
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertNotIn('id="sidebar"', body)
        self.assertNotIn('id="menu-button"', body)
        self.assertNotIn("Appearance", body)
        self.assertNotIn("data-theme-option", body)
        self.assertNotIn("data-accent-option", body)
        self.assertNotIn("gifted-theme", body)
        self.assertNotIn("gifted-accent", body)
        self.assertNotIn("data-signed-in", body)
        self.assertIn('data-theme="swallowtail"', body)

    def test_login_hides_drawer_menu_and_theme_boot(self) -> None:
        response = Client().get("/login/")
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertNotIn('id="sidebar"', body)
        self.assertNotIn('id="menu-button"', body)
        self.assertNotIn("Appearance", body)
        self.assertNotIn("data-theme-option", body)
        self.assertNotIn("data-accent-option", body)
        self.assertNotIn("gifted-theme", body)
        self.assertNotIn("gifted-accent", body)
        self.assertNotIn("data-signed-in", body)
        self.assertIn('data-theme="swallowtail"', body)


class SignedInShellTests(TestCase):
    def setUp(self) -> None:
        two_people()
        self.client = Client()
        self.client.login(username="ada", password=PASSWORD)

    def test_sidebar_links_to_settings_without_inline_switcher(self) -> None:
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="sidebar"')
        self.assertContains(response, 'id="menu-button"')
        self.assertContains(response, 'href="/settings/"')
        self.assertContains(response, "Settings")
        self.assertContains(response, "Feature request")
        self.assertContains(response, "Coming soon")
        self.assertContains(response, "Sign out")
        self.assertNotContains(response, "Appearance")
        self.assertNotContains(response, "data-theme-option")
        self.assertNotContains(response, "data-accent-option")
        self.assertContains(response, "gifted-theme")
        self.assertContains(response, "data-signed-in")
        self.assertContains(response, 'data-theme="swallowtail"')


class ThemeAwareIconCssTests(TestCase):
    def test_icon_css_covers_all_three_themes(self) -> None:
        css = _CSS.read_text()
        icon = _block(css, ".icon")
        self.assertIn("stroke-width: var(--icon-stroke);", icon)
        self.assertIn("stroke-linecap: var(--icon-linecap);", icon)
        self.assertIn("stroke-linejoin: var(--icon-linejoin);", icon)
        self.assertIn("fill: var(--icon-fill);", icon)
        tactile = _block(css, ':root,\nhtml[data-theme="tactile"]')
        dark = _block(css, 'html[data-theme="dark"]')
        retro = _block(css, 'html[data-theme="retro"]')
        self.assertIn("--icon-stroke: 2;", tactile)
        self.assertIn("--icon-linecap: round;", tactile)
        self.assertIn("--icon-stroke: 1.75;", dark)
        self.assertIn("--icon-linejoin: round;", dark)
        self.assertIn("--icon-linecap: square;", retro)
        self.assertIn("--icon-linejoin: miter;", retro)
        # Themes set icon tokens instead of repeating .icon and .chip rules.
        self.assertNotIn('html[data-theme="tactile"] .icon', css)
        self.assertNotIn('html[data-theme="dark"] .icon', css)
        self.assertNotIn('html[data-theme="tactile"] .chip', css)
        self.assertNotIn('html[data-theme="dark"] .chip', css)
        self.assertIn("box-shadow: var(--icon-chip-shadow);", _block(css, ".chip"))
        self.assertIn(
            "--icon-chip-shadow: 2px 2px 0 var(--line);",
            _block(css, 'html[data-theme="tactile"]'),
        )
        self.assertNotIn('html[data-theme="editorial"]', css)
        self.assertNotIn('html[data-theme="clean"] .icon', css)
        self.assertNotIn('html[data-theme="warm"] .icon', css)
        self.assertNotIn('html[data-theme="contrast"] .icon', css)
        self.assertNotIn('html[data-theme="editorial"] .chip', css)

    def test_icon_template_leaves_stroke_to_css(self) -> None:
        markup = _ICON.read_text()
        self.assertNotIn("stroke-width", markup)
        self.assertNotIn("stroke-linecap", markup)
        self.assertNotIn("stroke-linejoin", markup)
        self.assertIn('class="icon"', markup)


class ThemeLineupTests(TestCase):
    def setUp(self) -> None:
        two_people()
        self.client = Client()
        self.client.login(username="ada", password=PASSWORD)

    def test_css_defines_tactile_palette_without_editorial(self) -> None:
        css = _CSS.read_text()
        self.assertIn('html[data-theme="tactile"]', css)
        self.assertIn("--canvas: #fff8ec", css)
        self.assertIn("--surface: #ffffff", css)
        self.assertIn("--ink: #1a1917", css)
        self.assertIn("--muted: #555048", css)
        self.assertIn("--line: #1a1917", css)
        self.assertIn("--border-width: 2px", css)
        self.assertIn("3px 3px 0 #1a1917", css)
        tactile = _block(css, 'html[data-theme="tactile"]')
        self.assertIn("--button-border: var(--border-width) solid var(--line);", tactile)
        self.assertIn("--control-shadow: 2px 2px 0 var(--line);", tactile)
        self.assertIn("--badge-bg: var(--mustard);", tactile)
        self.assertIn("#e85d3f", css)
        self.assertIn("#f4c44e", css)
        self.assertIn("#3c8d6b", css)
        self.assertIn('"Trebuchet MS"', css)
        self.assertIn('"Avenir Next"', css)
        self.assertNotIn('html[data-theme="editorial"]', css)
        self.assertNotIn("--canvas: #f6f1e7", css)
        self.assertNotIn('Georgia, "Times New Roman", serif', css)
        self.assertNotIn("Warm Editorial Stationery", css)

    def test_legacy_theme_values_fall_back_to_default(self) -> None:
        base = _BASE.read_text()
        js = _JS.read_text()
        self.assertIn('if (!colors[theme]) theme = "swallowtail";', base)
        self.assertIn("function normalizeTheme(theme)", js)
        self.assertIn("THEME_COLORS[theme] ? theme : DEFAULT_THEME", js)
        self.assertIn("gifted-theme", base)
        self.assertIn("document.cookie", base)
        self.assertIn("document.cookie", js)
        for legacy in ("clean", "warm", "minimal", "contrast", "editorial"):
            self.assertNotIn(f"{legacy}:", base.split("var colors =", 1)[1].split(";", 1)[0])
            self.assertNotIn(f"{legacy}:", js.split("THEME_COLORS =", 1)[1].split(";", 1)[0])
        self.assertNotIn('editorial: "#F6F1E7"', base)
        self.assertNotIn('editorial: "#F6F1E7"', js)
        response = self.client.get("/settings/")
        self.assertContains(response, 'tactile: "#FFF8EC"')
        self.assertContains(response, 'dark: "#0F1117"')
        self.assertContains(response, 'retro: "#F4ECD8"')
        self.assertNotContains(response, 'editorial: "#F6F1E7"')
        self.assertContains(response, "gifted-theme")

    def test_logged_out_pages_stay_on_default_without_theme_boot(self) -> None:
        logged_out = Client()
        for path in ("/", "/login/"):
            with self.subTest(path=path):
                response = logged_out.get(path)
                body = response.content.decode()
                self.assertIn('data-theme="swallowtail"', body)
                self.assertNotIn("gifted-theme", body)
                self.assertNotIn("data-theme-option", body)
                self.assertNotIn('retro: "#F4ECD8"', body)


class RetroThemeTests(TestCase):
    def setUp(self) -> None:
        two_people()
        self.client = Client()
        self.client.login(username="ada", password=PASSWORD)

    def test_settings_offers_retro_theme(self) -> None:
        response = self.client.get("/settings/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Retro")
        self.assertContains(response, 'data-theme-option="retro"')

    def test_css_defines_retro_palette_type_and_chrome(self) -> None:
        css = _CSS.read_text()
        self.assertIn('html[data-theme="retro"]', css)
        self.assertIn("--canvas: #f4ecd8", css)
        self.assertIn("--surface: #fbf6e8", css)
        self.assertIn("--surface-soft: #e9dec3", css)
        self.assertIn("--ink: #1f1a14", css)
        self.assertIn("--muted: #5a4e3f", css)
        retro = _block(css, 'html[data-theme="retro"]')
        self.assertIn("--line: #1f1a14;", retro)
        self.assertIn("--border-width: 2px;", retro)
        self.assertIn("--shadow: 3px 3px 0 #1f1a14;", retro)
        self.assertIn("--control-shadow: 2px 2px 0 var(--line);", retro)
        self.assertIn("--button-border: var(--border-width) solid var(--line);", retro)
        self.assertIn('"Trebuchet MS"', css)
        self.assertIn('"IBM Plex Mono"', css)
        self.assertIn('html[data-theme="retro"][data-accent="indigo"]', css)
        self.assertIn('html[data-theme="retro"][data-accent="terracotta"]', css)
        self.assertIn('html[data-theme="retro"][data-accent="forest"]', css)
        self.assertIn('html[data-theme="retro"][data-accent="slate"]', css)
        self.assertIn('html[data-theme="retro"][data-accent="coral"]', css)

    def test_retro_icon_markup_and_css_toggle(self) -> None:
        markup = _ICON.read_text()
        css = _CSS.read_text()
        self.assertIn('class="icon-standard"', markup)
        self.assertIn('class="icon-retro"', markup)
        self.assertIn('shape-rendering="crispEdges"', markup)
        for name in (
            "home",
            "heart",
            "gift",
            "calendar",
            "people",
            "settings",
            "menu",
            "close",
            "plus",
            "logout",
            "chevron",
        ):
            self.assertIn(f'name == "{name}"', markup)
        retro_icon = _block(css, ".icon-retro")
        self.assertIn("display: none;", retro_icon)
        self.assertIn("stroke: none;", retro_icon)
        self.assertIn('html[data-theme="retro"] .icon-standard { display: none; }', css)
        self.assertIn('html[data-theme="retro"] .icon-retro { display: inline; }', css)
        retro = _block(css, 'html[data-theme="retro"]')
        self.assertIn("--icon-stroke: 2;", retro)
        self.assertIn("--icon-fill: currentColor;", retro)

    def test_theme_boot_allowlist_includes_retro(self) -> None:
        base = _BASE.read_text()
        js = _JS.read_text()
        self.assertIn('retro: "#F4ECD8"', base)
        self.assertIn('if (!colors[theme]) theme = "swallowtail";', base)
        self.assertIn('retro: "#F4ECD8"', js)
        self.assertIn("function normalizeTheme(theme)", js)
        self.assertIn("THEME_COLORS[theme] ? theme : DEFAULT_THEME", js)
        response = self.client.get("/settings/")
        self.assertContains(response, 'retro: "#F4ECD8"')
        self.assertContains(response, "gifted-theme")
