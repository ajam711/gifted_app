"""Invite links, connections, disconnecting and the privacy page."""

import re
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from domain import Invalid, NotFound
from gifts import invites
from gifts.models import Connection, Invite, Item, Person
from gifts.store import DjangoStore
from gifts.tests.harness import PASSWORD, two_people
from gifts.tests.test_google_sign_in import (
    WHAT_GIFTED_GETS,
    WHO_CAN_JOIN,
    come_back,
    google_on,
)

_CSRF = re.compile(rb'name="csrfmiddlewaretoken" value="[^"]+"')


def someone(name: str) -> tuple[Person, Client]:
    user = User.objects.create_user(name.lower(), f"{name.lower()}@example.com", PASSWORD)
    person = Person.objects.create(user=user, name=name, email=user.email)
    return person, signed_in(name.lower())


def signed_in(username: str) -> Client:
    client = Client()
    client.login(username=username, password=PASSWORD)
    return client


def page(client: Client, path: str) -> bytes:
    return _CSRF.sub(b"", client.get(path).content)


@google_on
class InviteTests(TestCase):
    def setUp(self) -> None:
        self.ada, self.ada_client = someone("Ada")
        self.kit, self.kit_client = someone("Kit")
        DjangoStore().add_item(self.ada.id, self.ada.id, "Secret telescope")
        self.ada_client.post("/invites/new/")
        self.invite = Invite.objects.get()
        self.path = f"/invite/{self.invite.token}/"

    def test_settings_shows_the_link_to_its_sender_only(self) -> None:
        link = f"http://testserver{self.path}"
        self.assertContains(self.ada_client.get("/settings/"), link)
        self.assertNotContains(self.kit_client.get("/settings/"), self.invite.token)
        self.assertGreaterEqual(len(self.invite.token), 32)

    def test_opening_the_link_changes_nothing_and_shows_only_a_name(self) -> None:
        for client in (Client(), self.kit_client):
            response = client.get(self.path)
            self.assertContains(response, "Share gift lists with Ada")
            self.assertNotContains(response, "Secret telescope")
            self.assertNotContains(response, "ada@example.com")
            self.assertIn("no-store", response["Cache-Control"])
            self.assertIn("noindex", response["X-Robots-Tag"])
            self.assertEqual(response["Referrer-Policy"], "same-origin")
        self.assertEqual(self.kit_client.get(f"{self.path}accept/").status_code, 405)
        self.assertEqual(Connection.objects.count(), 0)
        self.assertEqual(self.kit_client.get(f"/lists/{self.ada.id}/").status_code, 404)

    def test_a_newcomer_reads_what_gifted_gets_and_who_can_join(self) -> None:
        newcomer = Client().get(self.path)
        self.assertContains(newcomer, WHAT_GIFTED_GETS)
        self.assertContains(newcomer, WHO_CAN_JOIN)

    def test_accepting_connects_both_at_once(self) -> None:
        response = self.kit_client.post(f"{self.path}accept/", follow=True)
        self.assertContains(response, "You&#x27;re connected with Ada.")
        self.assertContains(self.kit_client.get("/their-list/"), "Secret telescope")
        self.assertContains(self.ada_client.get("/"), "Kit's list")
        self.assertNotContains(self.ada_client.get("/settings/"), self.invite.token)

    def test_accepting_needs_a_login_and_the_csrf_token(self) -> None:
        self.assertIn("/login/", Client().post(f"{self.path}accept/")["Location"])
        strict = Client(enforce_csrf_checks=True)
        strict.login(username="kit", password=PASSWORD)
        self.assertEqual(strict.post(f"{self.path}accept/").status_code, 403)
        self.assertEqual(Connection.objects.count(), 0)

    def test_someone_new_signs_up_from_the_link_and_lands_back_on_it(self) -> None:
        client = Client()
        self.assertContains(client.get(self.path), f'name="next" value="{self.path}"')
        response = come_back(client, data={"next": self.path}, email="new@example.com")
        self.assertEqual(response["Location"], self.path)
        self.assertEqual(Connection.objects.count(), 0)
        client.post(f"{self.path}accept/")
        self.assertContains(client.get("/their-list/"), "Secret telescope")

    def test_every_dead_link_gives_the_same_page_and_names_nobody(self) -> None:
        def make(**fields) -> str:
            now = timezone.now()
            values = {"created_at": now, "expires_at": now + timedelta(days=7), **fields}
            return Invite.objects.create(created_by=self.ada, **values).token

        now = timezone.now()
        dead = [
            make(accepted_at=now, accepted_by=self.kit),
            make(cancelled_at=now),
            make(expires_at=now - timedelta(seconds=1)),
            "made-up",
            self.invite.token[:-1],
        ]
        for client in (Client(), self.kit_client):
            pages = set()
            for token in dead:
                self.assertEqual(client.get(f"/invite/{token}/").status_code, 404)
                pages.add(page(client, f"/invite/{token}/"))
            self.assertEqual(len(pages), 1)
            self.assertNotIn(b"Ada", pages.pop())
        for token in dead:
            self.assertEqual(self.kit_client.post(f"/invite/{token}/accept/").status_code, 404)
        self.assertEqual(Connection.objects.count(), 0)

    def test_a_link_works_for_one_person(self) -> None:
        self.kit_client.post(f"{self.path}accept/")
        lee, lee_client = someone("Lee")
        self.assertEqual(lee_client.post(f"{self.path}accept/").status_code, 404)
        self.assertEqual(DjangoStore().partner_ids(lee.id), [])

    def test_a_link_used_up_between_reading_and_pressing_is_refused(self) -> None:
        found = invites.find(self.invite.token)
        Invite.objects.update(accepted_at=timezone.now())
        with (
            patch.object(invites, "find", return_value=found),
            self.assertRaises(NotFound),
        ):
            invites.accept(self.invite.token, self.kit)
        self.assertEqual(Connection.objects.count(), 0)

    def test_your_own_link_and_an_existing_connection_dont_use_it_up(self) -> None:
        self.assertContains(self.ada_client.get(self.path), "This is your invite link")
        self.ada_client.post(f"{self.path}accept/")
        DjangoStore().connect(self.ada.id, self.kit.id)
        self.assertContains(self.kit_client.get(self.path), "already connected with Ada")
        self.kit_client.post(f"{self.path}accept/")
        self.invite.refresh_from_db()
        self.assertIsNone(self.invite.accepted_at)

    def test_only_the_sender_can_cancel(self) -> None:
        self.kit_client.post(f"/invites/{self.invite.id}/cancel/")
        self.assertEqual(Client().get(self.path).status_code, 200)
        self.ada_client.post(f"/invites/{self.invite.id}/cancel/")
        self.assertEqual(Client().get(self.path).status_code, 404)

    def test_links_waiting_have_a_limit(self) -> None:
        for _ in range(invites.MAX_OPEN + 3):
            self.ada_client.post("/invites/new/")
        self.assertEqual(Invite.objects.count(), invites.MAX_OPEN)

    def test_a_turned_off_senders_link_is_dead(self) -> None:
        User.objects.filter(pk=self.ada.user_id).update(is_active=False)
        self.assertEqual(Client().get(self.path).status_code, 404)

    def test_a_login_without_a_list_cannot_accept(self) -> None:
        User.objects.create_user("staff", password=PASSWORD)
        staff = signed_in("staff")
        self.assertContains(staff.get(self.path), "no gift list")
        self.assertEqual(staff.post(f"{self.path}accept/").status_code, 404)

    def test_joining_leaves_a_kept_list_private_and_separate(self) -> None:
        kept = DjangoStore().keep_person(self.ada.id, "Kit", "kit@example.com")
        DjangoStore().add_item(self.ada.id, kept.id, "Surprise skis")
        self.kit_client.post(f"{self.path}accept/")
        for path in ("/", "/my-list/", "/their-list/", "/settings/"):
            self.assertNotContains(self.kit_client.get(path), "Surprise skis")
        self.assertEqual(self.kit_client.get(f"/lists/{kept.id}/").status_code, 404)
        self.assertContains(self.ada_client.get(f"/lists/{kept.id}/"), "Surprise skis")


@google_on
class DisconnectTests(TestCase):
    """Ada's list is shared with Bea and Cal."""

    def setUp(self) -> None:
        self.ada, self.bea = two_people()
        self.cal, self.cal_client = someone("Cal")
        self.store = DjangoStore()
        self.store.connect(self.ada.id, self.cal.id)
        self.item = self.store.add_item(
            self.bea.id, self.ada.id, "Telescope", giver_note="hidden at work"
        ).id
        self.store.react(self.ada.id, self.item, "liked")
        self.ada_client, self.bea_client = signed_in("ada"), signed_in("bea")

    def test_a_private_note_stays_with_its_writer(self) -> None:
        self.assertContains(self.bea_client.get("/their-list/"), "hidden at work")
        cal = self.cal_client.get("/their-list/")
        self.assertContains(cal, "Telescope")
        self.assertNotContains(cal, "hidden at work")

    def test_nothing_the_owner_sees_depends_on_a_claim(self) -> None:
        """Same pages before a claim, after it, and after disconnecting frees it."""

        paths = ("/", "/my-list/", "/settings/")
        unclaimed = [page(self.ada_client, path) for path in paths]
        self.store.claim(self.bea.id, self.item)
        self.assertEqual([page(self.ada_client, path) for path in paths], unclaimed)

        def after_disconnect(claimed: bool) -> list[bytes]:
            if not claimed:
                self.store.unclaim(self.bea.id, self.item)
            answer = self.ada_client.post(f"/people/{self.bea.id}/disconnect/", follow=True)
            pages = [_CSRF.sub(b"", answer.content)]
            pages += [page(self.ada_client, path) for path in paths]
            self.store.connect(self.ada.id, self.bea.id)
            self.store.claim(self.bea.id, self.item)
            return pages

        self.assertEqual(after_disconnect(claimed=True), after_disconnect(claimed=False))

    def test_disconnecting_ends_both_sides_and_frees_the_claim(self) -> None:
        self.store.claim(self.bea.id, self.item)
        self.bea_client.post(f"/people/{self.ada.id}/disconnect/")
        self.assertEqual(self.bea_client.get(f"/lists/{self.ada.id}/").status_code, 404)
        self.assertEqual(self.ada_client.get(f"/lists/{self.bea.id}/").status_code, 404)
        self.assertEqual(self.bea_client.post(f"/their-list/{self.item}/claim/").status_code, 302)
        self.assertIsNone(Item.objects.get(pk=self.item).claimed_by_id)
        self.assertEqual(self.store.claim(self.cal.id, self.item).claimed_by_id, self.cal.id)

    def test_a_given_gift_stays_in_received_from_the_giver(self) -> None:
        self.store.claim(self.bea.id, self.item)
        self.store.give(self.bea.id, self.item)
        self.store.disconnect(self.ada.id, self.bea.id)
        self.assertContains(self.ada_client.get("/my-list/"), "Bea")

    def test_strangers_kept_people_and_yourself_are_not_found(self) -> None:
        kept = self.store.keep_person(self.ada.id, "Grandma")
        self.assertEqual(self.bea_client.post(f"/people/{self.cal.id}/disconnect/").status_code, 404)
        for person_id in (kept.id, self.ada.id, 9999):
            self.assertEqual(
                self.ada_client.post(f"/people/{person_id}/disconnect/").status_code, 404
            )
        self.assertNotContains(self.ada_client.get("/settings/"), "Grandma")
        with self.assertRaises(Invalid):
            self.store.connect(self.bea.id, kept.id)

    @override_settings(GOOGLE_CLIENT_ID="")
    def test_without_invites_nobody_can_disconnect(self) -> None:
        """There would be no way to connect again."""

        self.assertNotContains(self.ada_client.get("/settings/"), "Disconnect")
        self.assertEqual(
            self.ada_client.post(f"/people/{self.bea.id}/disconnect/").status_code, 404
        )
        self.assertTrue(self.store.can_shop(self.ada.id, self.bea.id))

    def test_disconnecting_is_a_post(self) -> None:
        self.assertEqual(self.ada_client.get(f"/people/{self.bea.id}/disconnect/").status_code, 405)


class PrivacyPageTests(TestCase):
    def test_anyone_can_read_it(self) -> None:
        self.assertContains(Client().get("/privacy/"), "Ask the person who runs Gifted")
        self.assertContains(Client().get("/"), 'href="/privacy/"')

    def test_it_says_what_gifted_gets_and_who_can_join(self) -> None:
        page = Client().get("/privacy/")
        self.assertContains(page, "the ID number of your Google account")
        self.assertContains(page, "a link to your profile picture")
        self.assertContains(page, WHO_CAN_JOIN)

    @override_settings(CONTACT_EMAIL="hello@example.com")
    def test_it_shows_the_contact_address_when_there_is_one(self) -> None:
        self.assertContains(Client().get("/privacy/"), "mailto:hello@example.com")
