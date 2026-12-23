"""Owner delete on My list.

Ada owns the list, Bea shops it. A claimed delete must look exactly
like any other invalid delete: same status, same message, no claim
or giver-note fields in the owner's HTML.
"""

import re
from datetime import UTC, datetime

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.utils import timezone as dj_timezone

from gifts.models import Item, Person
from gifts.store import DjangoStore
from gifts.tests.harness import PASSWORD, two_people

NOW = datetime(2026, 9, 3, 12, 0, 0, tzinfo=UTC)
_CSRF = re.compile(rb'name="csrfmiddlewaretoken" value="[^"]+"')


def _liked(owner, name: str = "Kettle") -> Item:
    return Item.objects.create(
        owner=owner,
        added_by=owner,
        name=name,
        reaction="liked",
        reacted_at=dj_timezone.now(),
        created_at=dj_timezone.now(),
    )


def _normalize(body: bytes, item_id: int | None = None) -> bytes:
    body = _CSRF.sub(b"CSRF", body)
    if item_id is not None:
        body = body.replace(f"/my-list/{item_id}/".encode(), b"/my-list/ID/")
        body = body.replace(f"-{item_id}\"".encode(), b'-ID"')
    return body


class MyListDeleteHTTPTests(TestCase):
    def setUp(self) -> None:
        self.ada, self.bea = two_people()
        self.owner = Client()
        self.owner.login(username="ada", password=PASSWORD)
        self.shopper = Client()
        self.shopper.login(username="bea", password=PASSWORD)

    def test_my_list_shows_delete_confirm_on_owner_items(self) -> None:
        item = _liked(self.ada)
        page = self.owner.get("/my-list/")
        self.assertContains(page, '<details class="confirm">')
        self.assertContains(page, "Remove Kettle from this list?")
        self.assertContains(page, f'action="/my-list/{item.id}/delete/"')
        self.assertContains(page, "csrfmiddlewaretoken")
        self.assertNotContains(page, "giver_note")
        self.assertNotContains(page, "claimed_by")
        self.assertNotContains(page, "claim")

    def test_owner_deletes_unclaimed_item(self) -> None:
        item = _liked(self.ada)
        response = self.owner.post(f"/my-list/{item.id}/delete/", follow=True)
        self.assertEqual(response.redirect_chain, [("/my-list/", 302)])
        self.assertContains(response, "Deleted Kettle.")
        self.assertNotContains(response, f'action="/my-list/{item.id}/delete/"')
        self.assertFalse(Item.objects.filter(pk=item.id).exists())
        self.assertContains(response, "Nothing here yet.")

    def test_owner_delete_of_claimed_item_matches_missing_delete(self) -> None:
        """Claimed and missing deletes share one generic refusal."""

        item = _liked(self.ada, "Watch")
        self.shopper.post(
            f"/their-list/{item.id}/claim/",
        )
        item.refresh_from_db()
        self.assertEqual(item.claimed_by_id, self.bea.id)
        item.giver_note = "hide in the hall closet"
        item.save(update_fields=["giver_note"])

        claimed = self.owner.post(f"/my-list/{item.id}/delete/", follow=True)
        missing = self.owner.post("/my-list/9999/delete/", follow=True)

        self.assertEqual(claimed.status_code, missing.status_code)
        self.assertEqual(claimed.redirect_chain, [("/my-list/", 302)])
        self.assertEqual(claimed.redirect_chain, missing.redirect_chain)
        self.assertContains(claimed, "Could not delete that.")
        self.assertContains(missing, "Could not delete that.")
        self.assertContains(claimed, "Watch")
        self.assertContains(missing, "Watch")
        self.assertEqual(
            _normalize(claimed.content),
            _normalize(missing.content),
        )
        for response in (claimed, missing):
            self.assertNotContains(response, "claim")
            self.assertNotContains(response, "Claimed")
            self.assertNotContains(response, "giver_note")
            self.assertNotContains(response, "hide in the hall closet")
            self.assertNotContains(response, "Claimed by")
        self.assertTrue(Item.objects.filter(pk=item.id).exists())
        item.refresh_from_db()
        self.assertEqual(item.claimed_by_id, self.bea.id)

        mine = self.owner.get("/my-list/")
        self.assertContains(mine, "Watch")
        self.assertContains(mine, f'action="/my-list/{item.id}/delete/"')
        self.assertNotContains(mine, "claim")
        self.assertNotContains(mine, "giver_note")
        self.assertNotContains(mine, "hide in the hall closet")

    def test_owner_list_html_identical_after_claim_with_delete_button(self) -> None:
        item = _liked(self.ada, "Lamp")
        before = self.owner.get("/my-list/")
        self.shopper.post(f"/their-list/{item.id}/claim/")
        after = self.owner.get("/my-list/")
        self.assertEqual(
            _normalize(before.content, item.id),
            _normalize(after.content, item.id),
        )
        self.assertContains(after, f'action="/my-list/{item.id}/delete/"')

    def test_partner_and_stranger_cannot_delete_from_my_list(self) -> None:
        item = _liked(self.ada, "Record")
        stranger_user = User.objects.create_user("dee", "dee@example.com", PASSWORD)
        Person.objects.create(
            user=stranger_user, name="Dee", email="dee@example.com"
        )
        stranger = Client()
        stranger.login(username="dee", password=PASSWORD)

        for client in (self.shopper, stranger):
            denied = client.post(f"/my-list/{item.id}/delete/", follow=True)
            self.assertContains(denied, "Could not delete that.")
            self.assertNotContains(denied, "claim")
            self.assertTrue(Item.objects.filter(pk=item.id).exists())

        self.shopper.post(f"/their-list/{item.id}/claim/")
        claimed_denied = self.shopper.post(
            f"/my-list/{item.id}/delete/", follow=True
        )
        self.assertContains(claimed_denied, "Could not delete that.")
        self.assertNotContains(claimed_denied, "claim")
        item.refresh_from_db()
        self.assertEqual(item.claimed_by_id, self.bea.id)

    def test_login_required_and_get_is_not_allowed(self) -> None:
        item = _liked(self.ada)
        anonymous = Client().post(f"/my-list/{item.id}/delete/")
        self.assertEqual(anonymous.status_code, 302)
        self.assertIn("/login/", anonymous["Location"])
        self.assertTrue(Item.objects.filter(pk=item.id).exists())
        self.assertEqual(
            self.owner.get(f"/my-list/{item.id}/delete/").status_code, 405
        )

    def test_their_list_delete_still_works_for_a_kept_list(self) -> None:
        store = DjangoStore(now=lambda: NOW)
        grandma = store.keep_person(self.ada.id, "Grandma")
        kept = store.add_item(self.ada.id, grandma.id, "Scarf")
        page = self.owner.get(f"/lists/{grandma.id}/")
        self.assertContains(page, f'action="/their-list/{kept.id}/delete/"')
        own = _liked(self.ada, "Kettle")
        login_list = self.shopper.get("/their-list/")
        self.assertContains(login_list, "Kettle")
        self.assertNotContains(login_list, "/delete/")
        self.assertNotContains(
            login_list, f'action="/their-list/{own.id}/delete/"'
        )
        deleted = self.owner.post(
            f"/their-list/{kept.id}/delete/", follow=True
        )
        self.assertContains(deleted, "Deleted Scarf.")
        self.assertFalse(Item.objects.filter(pk=kept.id).exists())

    def test_their_list_delete_of_login_owner_item_still_refused_for_shopper(
        self,
    ) -> None:
        item = _liked(self.ada, "Mug")
        denied = self.shopper.post(
            f"/their-list/{item.id}/delete/", follow=True
        )
        self.assertContains(denied, "Could not delete that.")
        self.assertTrue(Item.objects.filter(pk=item.id).exists())
        owner_deleted = self.owner.post(
            f"/their-list/{item.id}/delete/", follow=True
        )
        self.assertContains(owner_deleted, "Deleted Mug.")
        self.assertFalse(Item.objects.filter(pk=item.id).exists())
