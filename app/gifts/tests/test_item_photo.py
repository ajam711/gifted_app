"""A gift's photo and the autofill endpoints: who sees them, what is kept."""

import base64
import json
import re
from unittest import mock

from django.contrib.auth.models import User
from django.core import signing
from django.core.cache import cache
from django.db import connection
from django.test import Client, SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from gifts import views
from gifts.link_lookup import Found, LookupFailed
from gifts.models import Connection, Item, ItemPhoto, Person
from gifts.photos import MAX_BYTES, jpeg_size, photo_key, read_photo
from gifts.tests.harness import (
    JPEG,
    JPEG_FORM_VALUE,
    PASSWORD,
    jpeg_sized,
    two_people,
)

LINK = "https://shop.example/kettle"


def form_value(data: bytes, kind: str = "image/jpeg") -> str:
    return f"data:{kind};base64,{base64.b64encode(data).decode()}"


class ReadPhotoTests(SimpleTestCase):
    def test_a_small_jpeg_is_kept_as_sent(self) -> None:
        self.assertEqual(read_photo(JPEG_FORM_VALUE), JPEG)
        self.assertEqual(jpeg_size(JPEG), (8, 6))
        self.assertEqual(read_photo(form_value(jpeg_sized(640, 480))), jpeg_sized(640, 480))

    def test_anything_else_is_dropped(self) -> None:
        for value in (
            "",
            "hello",
            LINK,
            "data:image/jpeg;base64,%%%",
            "data:image/jpeg;base64,é",
            form_value(b"<svg onload='alert(1)'/>"),
            form_value(b"<html>", "text/html"),
            form_value(JPEG, "image/svg+xml"),
            form_value(JPEG[:-2]),
            form_value(b"\xff\xd8\xff\xd9"),
            form_value(b"\xff\xd8\xff\xe0\x00\x00" * 4 + b"\xff\xd9"),
            form_value(jpeg_sized(641, 10)),
            form_value(jpeg_sized(10, 20_000)),
            form_value(jpeg_sized(0, 10)),
            form_value(JPEG[:-2] + b"\0" * MAX_BYTES + b"\xff\xd9"),
        ):
            with self.subTest(value=value[:60]):
                self.assertIsNone(read_photo(value))


class ItemPhotoTests(TestCase):
    def setUp(self) -> None:
        self.ada, self.bea = two_people()
        self.ada_client, self.bea_client = Client(), Client()
        self.ada_client.login(username="ada", password=PASSWORD)
        self.bea_client.login(username="bea", password=PASSWORD)

    def add(self, **fields) -> Item:
        self.ada_client.post(
            reverse("add_my_item"),
            {"name": "Kettle", "url": LINK, "photo_data": JPEG_FORM_VALUE, **fields},
        )
        return Item.objects.get()

    def photo(self, item: Item) -> str:
        return reverse("item_photo", args=[item.id, item.photo_key])

    def test_saved_with_the_gift_and_shown_on_both_lists(self) -> None:
        item = self.add()
        self.assertEqual(item.photo_key, photo_key(JPEG))
        self.assertEqual(bytes(item.photo.data), JPEG)
        for client, page in (
            (self.ada_client, "my_list"),
            (self.bea_client, "their_list"),
        ):
            with self.subTest(page=page):
                self.assertContains(client.get(reverse(page)), self.photo(item))
                response = client.get(self.photo(item))
                self.assertEqual(response.content, JPEG)
                self.assertEqual(response["Content-Type"], "image/jpeg")
                self.assertEqual(response["X-Content-Type-Options"], "nosniff")
                self.assertIn("private", response["Cache-Control"])

    def test_nobody_else_can_open_it(self) -> None:
        item = self.add()
        user = User.objects.create_user("cy", "cy@example.com", PASSWORD)
        cy = Person.objects.create(user=user, name="Cy")
        dee = Person.objects.create(
            user=User.objects.create_user("dee", "dee@example.com", PASSWORD), name="Dee"
        )
        # Cy uses the app and shops someone else's list, not Ada's.
        Connection.objects.create(person_a=cy, person_b=dee, created_at=timezone.now())
        stranger = Client()
        stranger.login(username="cy", password=PASSWORD)
        self.assertEqual(stranger.get(self.photo(item)).status_code, 404)
        self.assertEqual(Client().get(self.photo(item)).status_code, 302)

    def test_an_old_or_made_up_key_is_not_found(self) -> None:
        item = self.add()
        for key in ("0" * 16, "x"):
            url = reverse("item_photo", args=[item.id, key])
            self.assertEqual(self.ada_client.get(url).status_code, 404)

    def test_a_claim_changes_nothing_for_the_owner(self) -> None:
        item = self.add()
        before = self.ada_client.get(self.photo(item))
        self.bea_client.post(reverse("claim_item", args=[item.id]))
        self.assertIsNotNone(Item.objects.get().claimed_by_id)
        after = self.ada_client.get(self.photo(item))
        self.assertEqual(after.content, before.content)
        self.assertEqual(after.headers, before.headers)

    def test_editing_keeps_replaces_or_removes_it(self) -> None:
        item = self.add()
        edit = reverse("edit_my_item", args=[item.id])
        self.assertContains(self.ada_client.get(edit), f'data-saved="{self.photo(item)}"')
        self.ada_client.post(edit, {"name": "Kettle"})
        self.assertEqual(Item.objects.get().photo_key, item.photo_key)

        bigger = jpeg_sized(80, 60)
        self.ada_client.post(edit, {"name": "Kettle", "photo_data": form_value(bigger)})
        changed = Item.objects.get()
        self.assertEqual(bytes(changed.photo.data), bigger)
        self.assertEqual(self.ada_client.get(self.photo(item)).status_code, 404)
        self.assertEqual(self.ada_client.get(self.photo(changed)).status_code, 200)

        self.ada_client.post(edit, {"name": "Kettle", "remove_photo": "1"})
        self.assertIsNone(Item.objects.get().photo_key)
        self.assertEqual(ItemPhoto.objects.count(), 0)

    def test_only_the_person_who_added_the_gift_changes_its_photo(self) -> None:
        item = self.add()
        response = self.bea_client.post(
            reverse("edit_their_item", args=[item.id]), {"name": "X", "remove_photo": "1"}
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(ItemPhoto.objects.count(), 1)

    def test_a_bad_photo_never_stops_the_gift_being_saved(self) -> None:
        item = self.add(photo_data=form_value(b"<svg/>", "image/svg+xml"))
        self.assertEqual(item.name, "Kettle")
        self.assertIsNone(item.photo_key)

    def test_a_form_error_keeps_the_photo_in_the_form(self) -> None:
        response = self.ada_client.post(
            reverse("add_my_item"), {"name": " ", "photo_data": JPEG_FORM_VALUE}
        )
        self.assertContains(response, "Name is required")
        self.assertContains(response, JPEG_FORM_VALUE)

    def test_a_gift_with_no_link_can_have_a_photo(self) -> None:
        item = self.add(url="")
        self.assertIsNone(item.url)
        self.assertContains(self.bea_client.get(reverse("their_list")), self.photo(item))

    def test_a_photo_picked_after_removing_the_old_one_is_kept(self) -> None:
        item = self.add()
        picked = jpeg_sized(80, 60)
        self.ada_client.post(
            reverse("edit_my_item", args=[item.id]),
            {"name": "Kettle", "remove_photo": "1", "photo_data": form_value(picked)},
        )
        self.assertEqual(bytes(ItemPhoto.objects.get().data), picked)

    def test_the_picture_file_itself_is_never_sent(self) -> None:
        # photo.js shrinks it first. A file box with a name would send its name.
        page = self.ada_client.get(reverse("add_my_item")).content.decode()
        chooser = re.search(r'<input type="file"[^>]*>', page).group()
        self.assertIn('accept="image/*"', chooser)
        self.assertNotIn("name=", chooser)

    def test_the_photo_goes_with_its_gift(self) -> None:
        self.add().delete()
        self.assertEqual(ItemPhoto.objects.count(), 0)

    def test_lists_do_not_load_pictures(self) -> None:
        self.add()
        with CaptureQueriesContext(connection) as queries:
            self.ada_client.get(reverse("my_list"))
        self.assertFalse([q for q in queries if "gifts_itemphoto" in q["sql"]])


class LookUpTests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.addCleanup(cache.clear)
        self.ada, self.bea = two_people()
        self.client.login(username="ada", password=PASSWORD)

    def ask(self, found, url: str = LINK, client: Client | None = None) -> dict:
        with mock.patch.object(views, "look_up", side_effect=[found]) as self.look_up:
            response = (client or self.client).post(reverse("look_up_link"), {"url": url})
        self.assertEqual(response.status_code, 200)
        return json.loads(response.content)

    FOUND = Found(name="Kettle", price="48.00", images=("https://cdn.example/k.jpg",))

    def test_answers_with_what_the_page_says(self) -> None:
        answer = self.ask(self.FOUND, "shop.example/kettle")
        self.look_up.assert_called_once_with(LINK)
        self.assertEqual((answer["name"], answer["price"]), ("Kettle", "48.00"))
        self.assertNotIn("cdn.example", json.dumps(answer))
        self.assertEqual(Item.objects.count(), 0)

    def test_a_failed_lookup_is_an_ordinary_answer(self) -> None:
        for reason in ("refused", "slow", "unreadable"):
            with self.subTest(reason=reason):
                self.assertEqual(self.ask(LookupFailed(reason)), {"problem": reason})

    def test_a_link_the_form_would_refuse_is_not_opened(self) -> None:
        for url in ("", "http://shop.example/", "javascript:alert(1)", "https://"):
            with self.subTest(url=url):
                self.assertEqual(self.ask(self.FOUND, url), {"problem": "link"})
                self.look_up.assert_not_called()

    def test_signed_in_people_only_and_only_by_post(self) -> None:
        for name in ("look_up_link", "look_up_photo"):
            with self.subTest(name=name):
                response = Client().post(reverse(name), {"url": LINK})
                self.assertEqual(response.status_code, 302)
                self.assertEqual(self.client.get(reverse(name)).status_code, 405)
                strict = Client(enforce_csrf_checks=True)
                strict.login(username="ada", password=PASSWORD)
                self.assertEqual(strict.post(reverse(name)).status_code, 403)

    def test_too_many_in_a_minute(self) -> None:
        for _ in range(20):
            self.ask(self.FOUND)
        self.assertEqual(self.ask(self.FOUND), {"problem": "busy"})
        bea = Client()
        bea.login(username="bea", password=PASSWORD)
        self.assertEqual(self.ask(self.FOUND, client=bea)["name"], "Kettle")

    def photo(self, token: str, client: Client | None = None, **patch):
        with mock.patch.object(views, "fetch_photo", **patch) as self.fetch_photo:
            return (client or self.client).post(reverse("look_up_photo"), {"photo": token})

    def test_the_photo_is_passed_through(self) -> None:
        token = self.ask(self.FOUND)["photo"]
        response = self.photo(token, return_value=(JPEG, "image/jpeg"))
        self.fetch_photo.assert_called_once_with(["https://cdn.example/k.jpg"])
        self.assertEqual(response.content, JPEG)
        self.assertEqual(response["Cache-Control"], "no-store")
        failed = self.photo(token, side_effect=LookupFailed("refused"))
        self.assertEqual(failed.status_code, 204)

    def test_only_a_photo_this_person_just_looked_up(self) -> None:
        token = self.ask(self.FOUND)["photo"]
        bea = Client()
        bea.login(username="bea", password=PASSWORD)
        self.assertEqual(self.photo(token, bea).status_code, 404)
        made_up = signing.dumps({"person": self.ada.id, "images": [LINK]}, salt="other")
        for bad in ("", "https://10.0.0.5/", made_up):
            self.assertEqual(self.photo(bad).status_code, 404)
            self.fetch_photo.assert_not_called()

    def test_both_forms_offer_it(self) -> None:
        item = Item.objects.create(
            owner=self.ada, added_by=self.ada, name="Kettle", created_at=timezone.now()
        )
        for page in (
            reverse("add_my_item"),
            reverse("add_shop_item", args=[self.bea.id]),
            reverse("edit_my_item", args=[item.id]),
        ):
            with self.subTest(page=page):
                response = self.client.get(page)
                self.assertContains(response, f'data-look-up="{reverse("look_up_link")}"')
                self.assertContains(response, "data-photo-choose")
                # autofill.js uses what photo.js sets up.
                page = response.content.decode()
                self.assertLess(page.index("gifts/photo.js"), page.index("gifts/autofill.js"))
