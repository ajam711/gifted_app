"""Signing in with Google. Google itself is never called: its reply is faked."""

import base64
import io
import json
import time
from contextlib import redirect_stdout
from datetime import timedelta
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth.models import User
from django.db import IntegrityError
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from gifts import accounts, google
from gifts.google import GoogleError, GoogleIdentity
from gifts.models import GoogleAccount, Person
from gifts.store import DjangoStore
from gifts.tests.harness import PASSWORD, two_people

CLIENT_ID = "test-client"
# Google's policy wants everything Gifted gets named, so never "nothing else".
WHAT_GIFTED_GETS = "Gifted gets your name, email address and account ID from Google."
WHO_CAN_JOIN = "accounts are for people 13 and older."

google_on = override_settings(
    GOOGLE_CLIENT_ID=CLIENT_ID, GOOGLE_CLIENT_SECRET="test-secret", SIGNUPS_OPEN=True
)


def id_token(**changes) -> str:
    claims = {
        "iss": "https://accounts.google.com",
        "aud": CLIENT_ID,
        "exp": int(time.time()) + 3600,
        "nonce": "n",
        "sub": "sub-kit",
        "email": "kit@example.com",
        "email_verified": True,
        "given_name": "Kit",
        "name": "Kit Example",
        **changes,
    }
    body = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    return f"header.{body}.signature"


def come_back(client: Client, start: str = "/login/google/", data=None, **claims):
    """Press the button, then arrive back from Google as the person in ``claims``."""

    query = parse_qs(urlsplit(client.post(start, data or {})["Location"]).query)
    reply = {"id_token": id_token(nonce=query["nonce"][0], **claims)}
    with patch("gifts.google._post", return_value=reply) as post:
        response = client.get(
            "/login/google/callback/", {"state": query["state"][0], "code": "c"}
        )
    response.token_request = post.call_args
    return response


@google_on
class IdTokenTests(SimpleTestCase):
    def test_a_good_token_names_the_person(self) -> None:
        self.assertEqual(
            google.read_id_token(id_token(), "n"),
            GoogleIdentity(sub="sub-kit", email="kit@example.com", name="Kit"),
        )

    def test_a_name_is_found_even_when_google_sends_none(self) -> None:
        token = id_token(given_name=None, name=None)
        self.assertEqual(google.read_id_token(token, "n").name, "kit")

    def test_anything_wrong_is_refused(self) -> None:
        for wrong in (
            {"iss": "https://evil.example"},
            {"aud": "another-app"},
            {"aud": [CLIENT_ID, "another-app"]},
            {"exp": int(time.time()) - 3600},
            {"exp": None},
            {"nonce": "another"},
            {"nonce": None},
            {"sub": ""},
            {"sub": 12},
            {"sub": "x" * 256},
            {"email": None},
            {"email_verified": False},
            {"email_verified": "false"},
        ):
            with self.subTest(wrong), self.assertRaises(GoogleError):
                google.read_id_token(id_token(**wrong), "n")
        for token in (None, "", "a.b", "a.%%%.c", "a.W10.c"):
            with self.subTest(token), self.assertRaises(GoogleError):
                google.read_id_token(token, "n")

    def test_googles_refusal_keeps_details_out_of_the_error(self) -> None:
        body = io.BytesIO(
            b'{"error": "invalid_grant", "error_description": "secret detail"}'
        )
        refusal = HTTPError(google.TOKEN_URL, 400, "Bad Request", {}, body)
        with (
            patch("urllib.request.OpenerDirector.open", side_effect=refusal),
            self.assertRaises(GoogleError) as caught,
        ):
            google.identity_from_code("c", google.new_attempt(), "https://x.example/")
        self.assertEqual(str(caught.exception), "Google answered 400 invalid_grant")


class GoogleOffTests(TestCase):
    """Without keys, nothing about Google shows and none of its pages exist."""

    def test_everything_works_as_before(self) -> None:
        two_people()
        client = Client()
        self.assertNotContains(client.get("/login/"), "Google")
        self.assertEqual(client.post("/login/google/").status_code, 404)
        self.assertEqual(client.get("/login/google/callback/").status_code, 404)
        client.login(username="ada", password=PASSWORD)
        self.assertNotContains(client.get("/settings/"), "Google")
        self.assertNotContains(client.get("/"), "Invite someone")
        self.assertEqual(client.post("/invites/new/").status_code, 404)

    @override_settings(GOOGLE_CLIENT_ID=CLIENT_ID)
    def test_half_the_keys_is_still_off(self) -> None:
        self.assertFalse(google.enabled())


@google_on
class SignUpTests(TestCase):
    def test_the_trip_to_google_asks_for_name_and_email_only(self) -> None:
        client = Client()
        start = client.post("/login/google/")
        self.assertTrue(start["Location"].startswith(google.AUTH_URL + "?"))
        query = parse_qs(urlsplit(start["Location"]).query)
        self.assertEqual(query["scope"], ["openid email profile"])
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertEqual(
            query["redirect_uri"], ["http://testserver/login/google/callback/"]
        )
        self.assertNotIn("test-secret", start["Location"])
        self.assertEqual(client.get("/login/google/").status_code, 405)

    def test_the_password_box_does_not_grab_focus_from_the_google_button(self) -> None:
        self.assertNotContains(Client().get("/login/"), "autofocus")
        with self.settings(GOOGLE_CLIENT_ID=""):
            self.assertContains(Client().get("/login/"), "autofocus")

    def test_the_login_page_says_what_gifted_gets_and_who_can_join(self) -> None:
        page = Client().get("/login/")
        self.assertContains(page, WHAT_GIFTED_GETS)
        self.assertContains(page, WHO_CAN_JOIN)

    def test_starting_needs_the_csrf_token(self) -> None:
        self.assertEqual(
            Client(enforce_csrf_checks=True).post("/login/google/").status_code, 403
        )

    def test_someone_new_gets_an_account_with_an_empty_list(self) -> None:
        client = Client()
        response = come_back(client)
        self.assertRedirects(response, "/")
        fields = response.token_request.args[1]
        self.assertEqual(fields["grant_type"], "authorization_code")
        self.assertTrue(fields["code_verifier"])
        person = Person.objects.get()
        self.assertEqual((person.name, person.email), ("Kit", "kit@example.com"))
        self.assertIsNone(person.kept_by)
        user = person.user
        self.assertFalse(user.has_usable_password())
        self.assertFalse(user.is_staff or user.is_superuser)
        self.assertEqual(user.google_account.sub, "sub-kit")
        home = client.get("/")
        self.assertContains(home, "Invite someone")
        self.assertEqual(client.get("/my-list/").status_code, 200)
        self.assertEqual(client.get("/settings/").status_code, 200)
        self.assertEqual(client.get("/their-list/").status_code, 404)

    def test_coming_back_opens_the_same_account_even_with_a_new_email(self) -> None:
        come_back(Client())
        come_back(Client(), email="new@example.com", given_name="Kitty")
        self.assertEqual(Person.objects.get().name, "Kit")
        self.assertEqual(User.objects.count(), 1)

    def test_a_very_long_name_is_cut_and_an_empty_one_replaced(self) -> None:
        come_back(Client(), given_name="K" * 300)
        come_back(Client(), sub="s2", email="b@example.com", given_name="  ", name="  ")
        self.assertEqual(
            sorted(Person.objects.values_list("name", flat=True)), ["K" * 100, "Someone"]
        )

    def test_a_wrong_missing_or_reused_answer_gets_nobody_in(self) -> None:
        client = Client()
        query = parse_qs(urlsplit(client.post("/login/google/")["Location"]).query)
        with patch("gifts.google._post") as post:
            for params in (
                {"state": "wrong", "code": "c"},
                {"state": query["state"][0], "code": "c"},  # used up by the first try
                {"code": "c"},
                {},
            ):
                response = client.get("/login/google/callback/", params, follow=True)
                self.assertRedirects(response, "/login/")
                self.assertContains(response, "didn&#x27;t finish")
        post.assert_not_called()
        self.assertEqual(User.objects.count(), 0)

    def test_cancelling_on_googles_page_comes_back_to_login(self) -> None:
        client = Client()
        query = parse_qs(urlsplit(client.post("/login/google/")["Location"]).query)
        response = client.get(
            "/login/google/callback/",
            {"state": query["state"][0], "error": "access_denied"},
            follow=True,
        )
        self.assertContains(response, "didn&#x27;t finish")

    def test_an_old_attempt_is_refused(self) -> None:
        client = Client()
        query = parse_qs(urlsplit(client.post("/login/google/")["Location"]).query)
        later = time.time() + google.ATTEMPT_SECONDS + 5
        with (
            patch("gifts.account_views.time.time", return_value=later),
            patch("gifts.google._post") as post,
        ):
            client.get(
                "/login/google/callback/", {"state": query["state"][0], "code": "c"}
            )
        post.assert_not_called()

    def test_a_failure_at_google_is_logged_without_the_code(self) -> None:
        client = Client()
        query = parse_qs(urlsplit(client.post("/login/google/")["Location"]).query)
        with (
            patch("gifts.google._post", side_effect=GoogleError("Google answered 500 ")),
            self.assertLogs("gifts.account_views", "WARNING") as logs,
        ):
            client.get(
                "/login/google/callback/",
                {"state": query["state"][0], "code": "private-code"},
            )
        self.assertNotIn("private-code", "".join(logs.output))

    def test_after_signing_in_only_a_path_on_this_site_is_followed(self) -> None:
        for number, (asked, landed) in enumerate(
            (
                ("/my-list/", "/my-list/"),
                ("https://evil.example/", "/"),
                ("//evil.example/", "/"),
                ("/\\evil.example", "/"),
                ("javascript:alert(1)", "/"),
            )
        ):
            with self.subTest(asked):
                response = come_back(
                    Client(), data={"next": asked}, sub=f"s{number}",
                    email=f"{number}@example.com",
                )
                self.assertEqual(response["Location"], landed)

    @override_settings(SIGNUPS_OPEN=False)
    def test_paused_sign_ups_stop_new_people_only(self) -> None:
        response = come_back(Client())
        self.assertRedirects(response, "/login/")
        self.assertEqual(User.objects.count(), 0)
        self.assertContains(Client().get("/login/"), "New sign-ups are paused")
        self.assertContains(Client().get("/"), "Private beta")
        with self.settings(SIGNUPS_OPEN=True):
            come_back(Client())
            self.assertContains(Client().get("/"), "Open<br>beta")
        self.assertRedirects(come_back(Client()), "/")

    def test_a_day_has_a_limit_on_new_accounts(self) -> None:
        with patch.object(accounts, "NEW_ACCOUNTS_A_DAY", 1):
            come_back(Client())
            come_back(Client(), sub="s2", email="b@example.com")
            self.assertEqual(User.objects.count(), 1)
            GoogleAccount.objects.update(created_at=timezone.now() - timedelta(days=2))
            come_back(Client(), sub="s2", email="b@example.com")
            self.assertEqual(User.objects.count(), 2)

    def test_two_requests_at_once_make_one_account(self) -> None:
        identity = GoogleIdentity("sub-kit", "kit@example.com", "Kit")
        first, _new = accounts.user_for_google(identity)
        real = accounts._account
        answers = [None]
        with (
            patch.object(
                accounts, "_account", side_effect=lambda i: answers.pop() if answers else real(i)
            ),
            patch.object(accounts, "_refuse_a_second_account"),
        ):
            self.assertEqual(accounts.user_for_google(identity), (first, False))
        self.assertEqual((User.objects.count(), Person.objects.count()), (1, 1))

    def test_a_half_made_account_is_never_left_behind(self) -> None:
        with (
            patch.object(Person.objects, "create", side_effect=IntegrityError),
            self.assertRaises(IntegrityError),
        ):
            accounts.user_for_google(GoogleIdentity("s", "a@example.com", "A"))
        self.assertEqual(User.objects.count(), 0)

    def test_a_turned_off_account_stays_out(self) -> None:
        come_back(Client())
        User.objects.update(is_active=False)
        client = Client()
        self.assertRedirects(come_back(client), "/login/")
        self.assertNotIn("_auth_user_id", client.session)


@google_on
class NewAccountLineTests(TestCase):
    """The log gets one line for each new account, and nothing about the person."""

    LINE = "New account made with Google.\n"

    def printed(self, *args, **claims) -> str:
        out = io.StringIO()
        with redirect_stdout(out):
            come_back(*args, **claims)
        return out.getvalue()

    def test_a_new_account_writes_exactly_one_line(self) -> None:
        # The whole output, so a name, email or ID can't slip in beside it.
        self.assertEqual(self.printed(Client()), self.LINE)
        self.assertEqual(
            self.printed(Client(), sub="s2", email="b@example.com"), self.LINE
        )

    def test_logging_in_again_writes_nothing(self) -> None:
        self.printed(Client())
        self.assertEqual(self.printed(Client()), "")
        self.assertEqual(User.objects.count(), 1)

    def test_connecting_an_account_that_exists_writes_nothing(self) -> None:
        two_people()
        client = Client()
        client.login(username="ada", password=PASSWORD)
        self.assertEqual(self.printed(client, "/settings/google/"), "")
        self.assertEqual(GoogleAccount.objects.get().user.username, "ada")

    def test_being_turned_away_writes_nothing(self) -> None:
        with self.settings(SIGNUPS_OPEN=False):
            self.assertEqual(self.printed(Client()), "")
        two_people()
        self.assertEqual(self.printed(Client(), email="ada@example.com"), "")

    def test_an_account_that_was_not_saved_writes_nothing(self) -> None:
        out = io.StringIO()
        with (
            patch.object(Person.objects, "create", side_effect=IntegrityError),
            redirect_stdout(out),
            self.assertRaises(IntegrityError),
        ):
            accounts.user_for_google(GoogleIdentity("s", "a@example.com", "A"))
        self.assertEqual(out.getvalue(), "")


@google_on
class HandMadeAccountTests(TestCase):
    """Accounts made before Google keep their lists and their passwords."""

    def setUp(self) -> None:
        self.ada, self.bea = two_people()
        DjangoStore().add_item(self.ada.id, self.ada.id, "Kettle")
        self.client = Client()
        self.client.login(username="ada", password=PASSWORD)

    def test_a_matching_email_does_not_open_or_copy_the_account(self) -> None:
        stranger = Client()
        response = come_back(stranger, email="ADA@example.com")
        self.assertRedirects(response, "/login/", fetch_redirect_response=False)
        self.assertContains(stranger.get("/login/"), "Log in with your password")
        self.assertNotIn("_auth_user_id", stranger.session)
        self.assertEqual(User.objects.count(), 2)

    def test_a_kept_persons_email_is_never_mentioned_or_linked(self) -> None:
        kept = DjangoStore().keep_person(self.ada.id, "Grandma", "kit@example.com")
        client = Client()
        self.assertRedirects(come_back(client), "/")
        kept.refresh_from_db()
        self.assertIsNone(kept.user_id)
        self.assertNotContains(client.get("/"), "Ada")

    def test_connecting_in_settings_keeps_the_list_and_the_password(self) -> None:
        response = come_back(self.client, "/settings/google/", sub="sub-ada")
        self.assertRedirects(response, "/settings/")
        self.assertContains(
            self.client.get("/settings/"), "log in with Google as kit@example.com"
        )
        again = Client()
        self.assertRedirects(come_back(again, sub="sub-ada"), "/")
        self.assertContains(again.get("/my-list/"), "Kettle")
        self.assertTrue(Client().login(username="ada", password=PASSWORD))
        self.ada.refresh_from_db()
        self.assertEqual((self.ada.name, self.ada.email), ("Ada", "ada@example.com"))

    def test_connecting_needs_a_login(self) -> None:
        self.assertIn("/login/", Client().post("/settings/google/")["Location"])

    def test_one_google_account_opens_one_gifted_account(self) -> None:
        come_back(self.client, "/settings/google/", sub="sub-ada")
        bea = Client()
        bea.login(username="bea", password=PASSWORD)
        come_back(bea, "/settings/google/", sub="sub-ada")
        self.assertContains(bea.get("/settings/"), "already used by another")
        come_back(self.client, "/settings/google/", sub="sub-other")
        self.assertEqual(GoogleAccount.objects.get().sub, "sub-ada")

    def test_an_answer_for_one_person_does_not_connect_the_next(self) -> None:
        start = self.client.post("/settings/google/")
        query = parse_qs(urlsplit(start["Location"]).query)
        session = self.client.session
        session["google-attempt"] = {
            **session["google-attempt"], "connect_user_id": self.bea.user_id
        }
        session.save()
        with patch("gifts.google._post") as post:
            self.client.get(
                "/login/google/callback/", {"state": query["state"][0], "code": "c"}
            )
        post.assert_not_called()
        self.assertEqual(GoogleAccount.objects.count(), 0)
