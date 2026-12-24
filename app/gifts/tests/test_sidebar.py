"""Sidebar drawer keyboard-focusability and inert/hidden state management."""

from pathlib import Path

from django.test import Client, SimpleTestCase, TestCase

from gifts.tests.harness import PASSWORD, two_people

_JS = Path(__file__).resolve().parents[1] / "static" / "gifts" / "app.js"


class SidebarMarkupTests(TestCase):
    def test_closed_sidebar_starts_hidden_and_inert(self) -> None:
        two_people()
        client = Client()
        client.login(username="ada", password=PASSWORD)
        response = client.get("/")
        self.assertContains(
            response,
            '<aside class="sidebar" id="sidebar" hidden inert aria-hidden="true"',
        )


class SidebarScriptTests(SimpleTestCase):
    def test_sidebar_script_toggles_inert_and_restores_hidden_on_close(self) -> None:
        js = _JS.read_text()
        self.assertIn("sidebar.inert = false;", js)
        self.assertIn("sidebar.inert = true;", js)
        self.assertIn("sidebar.hidden = true;", js)
        self.assertIn("prefers-reduced-motion: reduce", js)
        self.assertIn('addEventListener("transitionend"', js)
