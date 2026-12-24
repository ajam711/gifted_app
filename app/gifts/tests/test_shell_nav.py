"""Shell navigation links across partner and kept-list configurations."""

from datetime import UTC, datetime

from django.contrib.auth.models import User
from django.test import Client, TestCase

from gifts.models import Connection, Person
from gifts.store import DjangoStore
from gifts.tests.harness import PASSWORD, two_people

NOW = datetime(2026, 9, 3, 12, 0, 0, tzinfo=UTC)


class ShellNavTheirListTests(TestCase):
    def setUp(self) -> None:
        self.ada, self.bea = two_people()
        self.store = DjangoStore(now=lambda: NOW)
        self.client = Client()
        self.client.login(username="ada", password=PASSWORD)

    def _bottom_nav(self, path: str = "/") -> str:
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        return body.split('<nav class="bottom-nav"', 1)[1].split("</nav>", 1)[0]

    def _sidebar(self, path: str = "/") -> str:
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        return body.split('<aside class="sidebar"', 1)[1].split("</aside>", 1)[0]

    def test_single_partner_uses_their_list_path(self) -> None:
        self.assertIn('href="/their-list/"', self._bottom_nav())
        self.assertIn('href="/their-list/"', self._sidebar())

    def test_kept_lists_keep_their_list_pointing_to_app_partner(self) -> None:
        self.store.keep_person(self.ada.id, "Grandma")
        self.store.keep_person(self.ada.id, "Uncle Bob")
        expected = f'href="/lists/{self.bea.id}/"'

        self.assertIn(expected, self._bottom_nav())
        self.assertIn(expected, self._sidebar())

        partner_page = self.client.get(f"/lists/{self.bea.id}/")
        self.assertEqual(partner_page.status_code, 200)
        self.assertContains(partner_page, f"{self.bea.name}'s list")
        nav = partner_page.content.decode().split('<nav class="bottom-nav"', 1)[1].split("</nav>", 1)[0]
        self.assertIn(f'class="nav-link is-active" href="/lists/{self.bea.id}/"', nav)

    def test_multiple_app_partners_fall_back_to_home(self) -> None:
        cal_user = User.objects.create_user("cal", "cal@example.com", PASSWORD)
        cal = Person.objects.create(user=cal_user, name="Cal", email="cal@example.com")
        low, high = (self.ada, cal) if self.ada.id < cal.id else (cal, self.ada)
        Connection.objects.create(person_a=low, person_b=high, created_at=NOW)

        nav = self._bottom_nav()
        self.assertNotIn("/their-list/", nav)
        self.assertNotIn(f"/lists/{self.bea.id}/", nav)
        self.assertEqual(nav.count('href="/"'), 2)

    def test_multiple_kept_lists_without_app_partner_fall_back_to_home(self) -> None:
        Connection.objects.all().delete()
        self.store.keep_person(self.ada.id, "Grandma")
        self.store.keep_person(self.ada.id, "Uncle Bob")

        nav = self._bottom_nav()
        self.assertNotIn("/their-list/", nav)
        self.assertEqual(nav.count('href="/"'), 2)

    def test_no_connections_falls_back_to_home(self) -> None:
        Connection.objects.all().delete()

        nav = self._bottom_nav()
        self.assertNotIn("/their-list/", nav)
        self.assertEqual(nav.count('href="/"'), 2)
