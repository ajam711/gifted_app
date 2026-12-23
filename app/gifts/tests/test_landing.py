"""Public home page for logged-out visitors.

Unauthenticated GET / is a 200 landing page. It must not leak anyone's
lists, names, or gift data. Protected routes stay behind login.
"""

import re
from pathlib import Path

from django.test import Client, TestCase

from gifts.store import DjangoStore
from gifts.tests.harness import PASSWORD, two_people

_CSS = Path(__file__).resolve().parents[1] / "static" / "gifts" / "app.css"


def _css_rule(css: str, selector: str) -> str:
    match = re.search(rf"{re.escape(selector)}\s*\{{([^}}]+)\}}", css)
    if match is None:
        raise AssertionError(f"missing CSS rule for {selector}")
    return match.group(1)


class LandingPageTests(TestCase):
    def setUp(self) -> None:
        self.ada, self.bea = two_people()
        DjangoStore().add_item(
            self.ada.id,
            self.ada.id,
            "Secret espresso machine",
            price_text="199",
            giver_note="Hide the receipt",
        )

    def test_unauthenticated_home_is_the_public_landing_page(self) -> None:
        response = Client().get("/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Private beta")
        self.assertContains(response, "Gift lists that keep the surprise.")
        self.assertContains(response, "Build your wishlist")
        self.assertContains(response, "claim gifts secretly")
        self.assertContains(response, 'href="/login/"')
        self.assertContains(response, "Sign in")
        self.assertContains(response, "Claimed")
        self.assertContains(response, "How it works")
        self.assertContains(response, "Keep your wishlist")
        self.assertContains(response, "Claim gifts in secret")
        self.assertContains(response, "Track important dates")
        self.assertContains(response, "home screen")
        self.assertNotContains(response, "Sign up")
        self.assertNotContains(response, "Welcome back")
        self.assertNotContains(response, "Keep a list")
        self.assertNotContains(response, 'id="sidebar"')
        self.assertNotContains(response, 'id="menu-button"')
        self.assertNotContains(response, "Appearance")
        self.assertNotContains(response, "data-theme-option")
        self.assertNotContains(response, "gifted-theme")
        self.assertContains(response, 'data-theme="clean"')

    def test_landing_page_does_not_leak_private_data(self) -> None:
        response = Client().get("/")
        body = response.content.decode()
        for private in (
            "Ada",
            "Bea",
            "ada@example.com",
            "bea@example.com",
            "Secret espresso machine",
            "Hide the receipt",
            "199",
            PASSWORD,
        ):
            self.assertNotIn(private, body)

    def test_protected_routes_still_require_login(self) -> None:
        client = Client()
        for path in ("/my-list/", "/their-list/", "/my-list/add/", "/lists/keep/", "/settings/"):
            with self.subTest(path=path):
                response = client.get(path)
                self.assertEqual(response.status_code, 302)
                self.assertIn("/login/", response["Location"])

    def test_landing_hero_and_footer_css_are_centered(self) -> None:
        css = _CSS.read_text()
        hero = _css_rule(css, ".landing-hero")
        lead = _css_rule(css, ".landing-lead")
        preview = _css_rule(css, ".landing-preview")
        pillars = _css_rule(css, ".landing-pillars li")
        pwa = _css_rule(css, ".landing-pwa")
        footer = _css_rule(css, ".landing-footer")

        self.assertIn("text-align: center", hero)
        self.assertIn("max-width:", lead)
        self.assertIn("margin-inline: auto", lead)
        self.assertIn("text-align: center", pwa)
        self.assertIn("text-align: center", footer)
        self.assertIn("text-align: left", preview)
        self.assertIn("text-align: left", pillars)
        self.assertNotIn("text-align: center", preview)
        self.assertNotIn("text-align: center", pillars)
