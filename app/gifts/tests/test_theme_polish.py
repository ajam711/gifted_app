"""Theme polish: Dark color-scheme, neutral --surface-soft, accent cookie cleanup, and swatch dots."""

from pathlib import Path

from django.test import Client, SimpleTestCase, TestCase

from gifts.tests.harness import PASSWORD, two_people

_STATIC = Path(__file__).resolve().parents[1] / "static" / "gifts"
_CSS = _STATIC / "app.css"
_JS = _STATIC / "app.js"
_BASE = Path(__file__).resolve().parents[1] / "templates" / "gifts" / "base.html"


class ThemePolishCssAndJsTests(SimpleTestCase):
    def test_dark_theme_declares_color_scheme_and_neutral_surface_soft(self) -> None:
        css = _CSS.read_text()
        base = _BASE.read_text()
        self.assertIn('<meta name="color-scheme" content="light dark">', base)
        dark_block = css.split('html[data-theme="dark"] {', 1)[1].split("}", 1)[0]
        self.assertIn("color-scheme: dark;", dark_block)
        self.assertIn("--surface-soft: #272a33;", dark_block)
        self.assertNotIn("--surface-soft: #1e1b4b;", dark_block)

    def test_swatch_dots_follow_theme_tokens(self) -> None:
        css = _CSS.read_text()
        for accent in ("coral", "terracotta", "forest", "indigo", "slate"):
            with self.subTest(accent=accent):
                self.assertIn(
                    f'.swatch[data-accent-option="{accent}"] .swatch-dot {{ background: var(--swatch-{accent}); }}',
                    css,
                )
        dark_block = css.split('html[data-theme="dark"] {', 1)[1].split("}", 1)[0]
        self.assertIn("--swatch-coral: #ff9d8c;", dark_block)
        self.assertIn("--swatch-forest: #86cbae;", dark_block)
        self.assertIn("--swatch-indigo: #a3acfa;", dark_block)

    def test_deselecting_accent_clears_cookie(self) -> None:
        js = _JS.read_text()
        self.assertIn("function clearCookie(name)", js)
        self.assertIn("max-age=0", js)
        self.assertIn("else clearCookie(ACCENT_KEY);", js)


class SettingsSwatchMarkupTests(TestCase):
    def test_settings_swatch_dots_omit_hardcoded_inline_backgrounds(self) -> None:
        two_people()
        client = Client()
        client.login(username="ada", password=PASSWORD)
        response = client.get("/settings/")
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertNotIn('class="swatch-dot" style=', body)
        self.assertEqual(body.count('class="swatch-dot"'), 5)
