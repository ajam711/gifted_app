"""Folded rename form on kept lists, self-rename on Settings, and folded shopper history."""

from django.test import Client, TestCase

from gifts.store import DjangoStore
from gifts.tests.harness import PASSWORD, two_people


class FoldLayoutTests(TestCase):
    def setUp(self) -> None:
        self.ada, self.bea = two_people()
        self.store = DjangoStore()
        self.ada_client = Client()
        self.ada_client.login(username="ada", password=PASSWORD)

    def test_kept_person_rename_is_folded_on_their_list(self) -> None:
        grandma = self.store.keep_person(self.ada.id, "Grandma")
        response = self.ada_client.get(f"/lists/{grandma.id}/")
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertIn("<span>Rename Grandma</span>", body)
        self.assertIn(f'action="/people/{grandma.id}/rename/"', body)
        self.assertNotIn('<details class="fold" open>\n      <summary>\n        <span>Rename Grandma</span>', body)

    def test_shopper_history_sections_start_collapsed_by_default(self) -> None:
        nope = self.store.add_item(self.ada.id, self.bea.id, "Candle")
        self.store.react(self.bea.id, nope.id, "disliked")
        elsewhere = self.store.add_item(self.bea.id, self.bea.id, "Skillet")
        self.store.receive(self.bea.id, elsewhere.id, "Mom")
        given = self.store.add_item(self.bea.id, self.bea.id, "Grinder")
        self.store.claim(self.ada.id, given.id)
        self.store.give(self.ada.id, given.id)

        response = self.ada_client.get("/their-list/")
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertIn('<span id="disliked-heading">Not for Bea (1)</span>', body)
        self.assertIn('<span id="elsewhere-heading">Bea already has (1)</span>', body)
        self.assertIn('<span id="given-heading">Gifts given to Bea (1)</span>', body)
        self.assertNotIn('<details class="fold" open>', body)

    def test_claim_release_notice_auto_opens_history_folds(self) -> None:
        disliked_claimed = self.store.add_item(self.bea.id, self.bea.id, "Mug")
        self.store.claim(self.ada.id, disliked_claimed.id)
        self.store.react(self.bea.id, disliked_claimed.id, "disliked")

        elsewhere_claimed = self.store.add_item(self.bea.id, self.bea.id, "Kettle")
        self.store.claim(self.ada.id, elsewhere_claimed.id)
        self.store.receive(self.bea.id, elsewhere_claimed.id, "Aunt")

        response = self.ada_client.get("/their-list/")
        body = response.content.decode()
        self.assertEqual(body.count('<details class="fold" open>'), 2)
        self.assertIn("said no to this after you claimed it", body)
        self.assertIn("got this from someone else after you claimed it", body)

    def test_highlighted_given_item_auto_opens_given_fold(self) -> None:
        given = self.store.add_item(self.bea.id, self.bea.id, "Grinder")
        self.store.claim(self.ada.id, given.id)
        self.store.give(self.ada.id, given.id)

        response = self.ada_client.get(f"/their-list/?item={given.id}")
        body = response.content.decode()
        self.assertEqual(body.count('<details class="fold" open>'), 1)
        self.assertIn('<span id="given-heading">Gifts given to Bea (1)</span>', body)
