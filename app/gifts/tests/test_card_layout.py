"""Compact item card link row, shopper action button alignment, and form spacing."""

from pathlib import Path

from django.test import Client, SimpleTestCase, TestCase

from gifts.store import DjangoStore
from gifts.tests.harness import PASSWORD, two_people

_CSS = Path(__file__).resolve().parents[1] / "static" / "gifts" / "app.css"


class CardLayoutMarkupTests(TestCase):
    def setUp(self) -> None:
        self.ada, self.bea = two_people()
        self.store = DjangoStore()
        self.ada_client = Client()
        self.ada_client.login(username="ada", password=PASSWORD)

    def test_owner_item_groups_open_link_and_edit_in_item_links_row(self) -> None:
        self.store.add_item(
            self.ada.id, self.ada.id, "Kettle", url="https://example.com/kettle"
        )
        response = self.ada_client.get("/my-list/")
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertIn('<div class="item-links">', body)
        row = body.split('<div class="item-links">', 1)[1].split("</div>", 1)[0]
        self.assertIn("Open link", row)
        self.assertIn(">Edit<", row)

    def test_owner_item_without_url_or_edit_omits_item_links_row(self) -> None:
        self.store.add_item(self.bea.id, self.ada.id, "Partner suggestion")
        response = self.ada_client.get("/my-list/")
        self.assertNotIn('<div class="item-links">', response.content.decode())

    def test_shopper_claimed_item_uses_item_links_and_inline_unclaim_form(self) -> None:
        item = self.store.add_item(
            self.ada.id, self.bea.id, "Apron", url="https://example.com/apron"
        )
        self.store.react(self.bea.id, item.id, "liked")
        self.store.claim(self.ada.id, item.id)

        response = self.ada_client.get("/their-list/")
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertIn('<div class="item-links">', body)
        row = body.split('<div class="item-links">', 1)[1].split("</div>", 1)[0]
        self.assertIn("Open link", row)
        self.assertIn(">Edit<", row)
        self.assertIn(
            f'action="/their-list/{item.id}/unclaim/" class="inline-form"', body
        )


class CardLayoutCssTests(SimpleTestCase):
    def test_css_compacts_item_links_aligns_confirm_buttons_and_spaces_form_list(
        self,
    ) -> None:
        css = _CSS.read_text()
        self.assertIn(".item-links {", css)
        self.assertIn(".react-actions > .confirm { flex: 1 1 8rem; }", css)
        self.assertIn(".react-actions > .confirm > summary { width: 100%; }", css)
        self.assertIn(".add-item + .items { margin-top: 0.9rem; }", css)
