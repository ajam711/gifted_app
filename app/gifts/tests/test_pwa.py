"""PWA endpoints and the Clean & modern shell markup."""

import json
import re

from django.test import Client, TestCase

from gifts.tests.harness import PASSWORD, two_people

_CSRF = re.compile(rb'name="csrfmiddlewaretoken" value="[^"]+"')


class PWAEndpointTests(TestCase):
    def test_manifest_is_served_at_root(self) -> None:
        response = self.client.get("/manifest.webmanifest")
        self.assertEqual(response.status_code, 200)
        self.assertIn("application/manifest+json", response["Content-Type"])
        payload = json.loads(response.content)
        self.assertEqual(payload["name"], "Gifted")
        self.assertEqual(payload["short_name"], "Gifted")
        self.assertEqual(payload["display"], "standalone")
        self.assertEqual(payload["start_url"], "/")
        self.assertEqual(payload["theme_color"], "#4F46E5")
        self.assertEqual(payload["background_color"], "#F5F6F8")
        sizes = {icon["sizes"] for icon in payload["icons"]}
        self.assertIn("192x192", sizes)
        self.assertIn("512x512", sizes)

    def test_service_worker_is_root_scoped(self) -> None:
        response = self.client.get("/sw.js")
        self.assertEqual(response.status_code, 200)
        self.assertIn("javascript", response["Content-Type"])
        self.assertEqual(response["Service-Worker-Allowed"], "/")
        body = response.content.decode()
        self.assertIn("gifted-shell-v1", body)
        self.assertIn("isHTML", body)
        self.assertIn("event.respondWith(fetch(request))", body)

    def test_html_pages_advertise_the_pwa_shell(self) -> None:
        two_people()
        client = Client()
        client.login(username="ada", password=PASSWORD)
        page = client.get("/")
        self.assertContains(page, 'rel="manifest"')
        self.assertContains(page, "viewport-fit=cover")
        self.assertContains(page, 'name="theme-color"')
        self.assertContains(page, "apple-mobile-web-app-capable")
        self.assertContains(page, "apple-touch-icon")
        self.assertContains(page, 'id="sidebar"')
        self.assertContains(page, "Clean &amp; modern")
        self.assertContains(page, "Warm &amp; cozy")
        self.assertContains(page, "Minimal &amp; high-contrast")
        self.assertContains(page, 'data-theme-option="dark"')
        self.assertContains(page, "Feature request")
        self.assertContains(page, "Coming soon")
        self.assertContains(page, 'class="bottom-nav"')
        self.assertContains(page, "gifted-theme")


class ShellSecrecyTests(TestCase):
    def setUp(self) -> None:
        self.ada, self.bea = two_people()
        self.owner = Client()
        self.owner.login(username="ada", password=PASSWORD)
        self.shopper = Client()
        self.shopper.login(username="bea", password=PASSWORD)

    def test_my_list_keeps_owner_secrecy_and_actions(self) -> None:
        self.shopper.post("/their-list/add/", {"name": "Suggestion"})
        self.owner.post("/my-list/add/", {"name": "Kettle"})
        page = self.owner.get("/my-list/")
        self.assertContains(page, "Like")
        self.assertContains(page, "Dislike")
        self.assertContains(page, "Got it elsewhere")
        self.assertContains(page, "Needs a reaction")
        self.assertNotContains(page, "Delete")
        self.assertNotContains(page, "claimed")
        self.assertNotContains(page, "giver_note")
        self.assertNotContains(page, "Private note")
        self.assertContains(page, 'hx-target="main"')
        self.assertContains(page, 'hx-swap="outerHTML"')

    def test_claim_does_not_change_owner_html(self) -> None:
        self.owner.post("/my-list/add/", {"name": "Lamp"})
        self.owner.get("/my-list/")
        before = self.owner.get("/my-list/")
        item_id = before.context["liked"][0].id
        self.shopper.post(f"/their-list/{item_id}/claim/")
        after = self.owner.get("/my-list/")
        self.assertEqual(_CSRF.sub(b"CSRF", before.content), _CSRF.sub(b"CSRF", after.content))
