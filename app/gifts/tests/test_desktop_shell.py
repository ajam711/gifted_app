"""Desktop shell width alignment and active sidebar link highlighting."""

from pathlib import Path

from django.test import Client, SimpleTestCase, TestCase

from gifts.tests.harness import PASSWORD, two_people

_CSS = Path(__file__).resolve().parents[1] / "static" / "gifts" / "app.css"


class SidebarActiveStateTests(TestCase):
    def setUp(self) -> None:
        two_people()
        self.client = Client()
        self.client.login(username="ada", password=PASSWORD)

    def _sidebar(self, path: str) -> str:
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        return body.split('<aside class="sidebar"', 1)[1].split("</aside>", 1)[0]

    def test_sidebar_highlights_the_active_section(self) -> None:
        cases = [
            ("/", 'class="side-link is-active" href="/" aria-current="page"'),
            (
                "/my-list/",
                'class="side-link is-active" href="/my-list/" aria-current="page"',
            ),
            (
                "/their-list/",
                'class="side-link is-active" href="/their-list/" aria-current="page"',
            ),
            (
                "/settings/",
                'class="side-link is-active" href="/settings/" aria-current="page"',
            ),
        ]
        for path, expected in cases:
            with self.subTest(path=path):
                sidebar = self._sidebar(path)
                self.assertIn(expected, sidebar)
                self.assertEqual(sidebar.count("side-link is-active"), 1)

    def test_shell_renders_inner_alignment_containers(self) -> None:
        response = self.client.get("/")
        self.assertContains(response, '<div class="topbar-inner">')
        self.assertContains(response, '<div class="bottom-nav-inner">')


class DesktopShellCssTests(SimpleTestCase):
    def test_shell_chrome_aligns_to_main_column_width_and_styles_active_sidebar(
        self,
    ) -> None:
        css = _CSS.read_text()
        self.assertIn(".topbar-inner {", css)
        self.assertIn(".bottom-nav-inner {", css)
        self.assertIn("body:has(.landing-hero) .topbar-inner", css)
        self.assertIn(".side-link.is-active {", css)
        for theme in ("keepsake", "swallowtail", "retro", "postmark", "forge", "christmas"):
            with self.subTest(theme=theme):
                self.assertIn(f'html[data-theme="{theme}"] .side-link.is-active', css)
