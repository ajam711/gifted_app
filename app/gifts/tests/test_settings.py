"""Signed-in settings, logged-out chrome, and theme-aware icon CSS."""

from pathlib import Path

from django.test import Client, TestCase

from gifts.tests.harness import PASSWORD, two_people

_CSS = Path(__file__).resolve().parents[1] / "static" / "gifts" / "app.css"
_ICON = Path(__file__).resolve().parents[1] / "templates" / "gifts" / "_icon.html"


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
        self.assertContains(response, "Clean &amp; modern")
        self.assertContains(response, "Warm &amp; cozy")
        self.assertContains(response, "Minimal &amp; high-contrast")
        self.assertContains(response, 'data-theme-option="dark"')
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
        self.assertIn('data-theme="clean"', body)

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
        self.assertIn('data-theme="clean"', body)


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


class ThemeAwareIconCssTests(TestCase):
    def test_icon_css_covers_all_four_themes(self) -> None:
        css = _CSS.read_text()
        self.assertIn('html[data-theme="clean"] .icon', css)
        self.assertIn('html[data-theme="warm"] .icon', css)
        self.assertIn('html[data-theme="contrast"] .icon', css)
        self.assertIn('html[data-theme="dark"] .icon', css)
        self.assertIn("stroke-width: 1.75", css)
        self.assertIn("stroke-linecap: round", css)
        self.assertIn("stroke-linejoin: round", css)
        self.assertIn("stroke-linecap: square", css)
        self.assertIn("stroke-linejoin: miter", css)
        self.assertIn("color-mix(in srgb, var(--accent) 22%, transparent)", css)
        self.assertIn("--icon-chip-radius: 999px", css)
        self.assertIn("border: 1.5px solid #111111", css)

    def test_icon_template_leaves_stroke_to_css(self) -> None:
        markup = _ICON.read_text()
        self.assertNotIn("stroke-width", markup)
        self.assertNotIn("stroke-linecap", markup)
        self.assertNotIn("stroke-linejoin", markup)
        self.assertIn('class="icon"', markup)
