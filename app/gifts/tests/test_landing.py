"""Public home page for logged-out visitors.

Unauthenticated GET / is a 200 landing page. It must not leak anyone's
lists, names, or gift data. Protected routes stay behind login.
"""

import re
from pathlib import Path

from django.test import Client, TestCase

from gifts.store import DjangoStore
from gifts.tests.harness import PASSWORD, two_people

_STATIC = Path(__file__).resolve().parents[1] / "static" / "gifts"
_LANDING_CSS = _STATIC / "landing.css"
_LANDING_JS = _STATIC / "landing.js"
_TABS = ("claim", "deliver", "suggest", "dates", "keep", "themes")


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
        self.assertContains(response, "Gift lists for two, with zero accidental spoilers.")
        self.assertContains(response, "Build your wishlist")
        self.assertContains(response, "claim gifts in secret")
        self.assertContains(response, 'href="/login/"')
        self.assertContains(response, "Sign in")
        self.assertContains(response, "How it works")
        self.assertContains(response, "home screen")
        self.assertNotContains(response, "Sign up")
        self.assertNotContains(response, "Welcome back")
        self.assertNotContains(response, 'id="sidebar"')
        self.assertNotContains(response, 'id="menu-button"')
        self.assertNotContains(response, "Appearance")
        self.assertNotContains(response, "data-theme-option")
        self.assertNotContains(response, "gifted-theme")
        self.assertContains(response, 'data-theme="postmark"')

    def test_sample_screens_are_pictures_not_forms(self) -> None:
        body = Client().get("/").content.decode()
        for live in ("<form", "<input", "hx-post", "csrfmiddlewaretoken"):
            with self.subTest(live=live):
                self.assertNotIn(live, body)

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


class LandingTabsTests(TestCase):
    def setUp(self) -> None:
        self.body = Client().get("/").content.decode()

    def test_each_tab_opens_its_own_panel(self) -> None:
        tabs = re.findall(r'role="tab" id="([\w-]+)" aria-controls="([\w-]+)" aria-selected="(\w+)"', self.body)
        self.assertEqual([panel for _, panel, _ in tabs], [f"lp-{name}" for name in _TABS])
        self.assertEqual([selected for *_, selected in tabs], ["true"] + ["false"] * 5)
        for tab, panel, _ in tabs:
            with self.subTest(tab=tab):
                self.assertIn(f'role="tabpanel" id="{panel}" aria-labelledby="{tab}"', self.body)

    def test_panels_hide_only_when_the_script_can_open_them(self) -> None:
        css = _LANDING_CSS.read_text()
        self.assertIn(".lp-js .lp-panel:not(.is-open) { display: none; }", css)
        self.assertEqual(css.count(":not(.is-open)"), 1)
        self.assertIn("display: none", _css_rule(css, "\n.lp-dock"))
        self.assertIn("position: sticky", _css_rule(css, ".lp-js .lp-dock"))

    def test_every_state_the_script_names_is_on_the_page(self) -> None:
        js = _LANDING_JS.read_text()
        states = set(re.findall(r'\b(maya|theo): "(\w+)"', js))
        self.assertGreaterEqual(len(states), 14)
        for phone, state in states:
            with self.subTest(phone=phone, state=state):
                self.assertIn(f'<template id="lp-{phone}-{state}">', self.body)


class LandingSecrecyTests(TestCase):
    """The page teaches that owners never see a claim, so its own sample of
    the owner's phone must not hint at one either."""

    def setUp(self) -> None:
        self.body = Client().get("/").content.decode()

    def _state(self, name: str) -> str:
        found = re.search(rf'<template id="{name}">(.*?)</template>', self.body, re.DOTALL)
        assert found, name
        return " ".join(found[1].split())

    def test_theos_phone_never_hints_at_a_claim(self) -> None:
        for state in ("liked", "before", "pending", "yes", "no"):
            screen = self._state(f"lp-theo-{state}").lower()
            for hint in ("claim", "stamp", "mark sent", "maya", "private note"):
                with self.subTest(state=state, hint=hint):
                    self.assertNotIn(hint, screen)

    def test_only_handing_over_changes_theos_phone(self) -> None:
        js = _LANDING_JS.read_text()
        for flow in ("claim", "deliver"):
            block = re.search(rf"\n    {flow}: \{{(.*?)\n    \}},", js, re.DOTALL)
            assert block, flow
            for act in ("claim", "unclaim", "ask"):
                with self.subTest(flow=flow, act=act):
                    line = re.search(rf"\n      {act}: (.*)", block[1])
                    assert line, act
                    self.assertNotIn("theo", line[1])

    def test_theo_sees_the_same_before_and_after_the_stamp(self) -> None:
        screens = re.findall(r'<div data-slot="theo">(.*?)</section></div>', " ".join(self.body.split()).replace("</section> </div>", "</section></div>"))
        liked = self._state("lp-theo-liked").removesuffix("</section>").strip()
        self.assertEqual([screen.strip() for screen in screens[:2]], [liked, liked])
