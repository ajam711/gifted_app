"""In-app ImportantDate add, edit, and delete.

Owner and anyone who can shop may manage dates. A stranger is refused
on every action. Home's countdown badge follows the stored dates.
"""

from datetime import timedelta

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.utils import timezone

from domain import Forbidden, Invalid
from gifts.models import ImportantDate, Item, Person
from gifts.store import DjangoStore
from gifts.tests.harness import PASSWORD, two_people


class DjangoStoreImportantDateTests(TestCase):
    def setUp(self) -> None:
        self.ada, self.bea = two_people()
        self.store = DjangoStore()

    def test_owner_and_partner_roundtrip(self) -> None:
        saved = self.store.add_important_date(
            self.ada.id, self.ada.id, "Birthday", 9, 15
        )
        self.assertIsNone(saved.year)
        edited = self.store.edit_important_date(
            self.bea.id, saved.id, "Ada day", 10, 1, 2026
        )
        self.assertEqual(edited.label, "Ada day")
        self.assertEqual(edited.year, 2026)
        self.store.delete_important_date(self.ada.id, saved.id)
        self.assertEqual(ImportantDate.objects.count(), 0)

    def test_stranger_is_denied(self) -> None:
        cal_user = User.objects.create_user("cal", "cal@example.com", PASSWORD)
        cal = Person.objects.create(
            user=cal_user, name="Cal", email="cal@example.com"
        )
        saved = self.store.add_important_date(
            self.ada.id, self.ada.id, "Birthday", 9, 15
        )
        with self.assertRaises(Forbidden):
            self.store.add_important_date(cal.id, self.ada.id, "Nope", 1, 1)
        with self.assertRaises(Forbidden):
            self.store.edit_important_date(cal.id, saved.id, "Nope", 1, 1)
        with self.assertRaises(Forbidden):
            self.store.delete_important_date(cal.id, saved.id)
        self.assertEqual(ImportantDate.objects.get(pk=saved.id).label, "Birthday")

    def test_invalid_dates_are_rejected(self) -> None:
        with self.assertRaises(Invalid):
            self.store.add_important_date(self.ada.id, self.ada.id, "", 9, 15)
        with self.assertRaises(Invalid):
            self.store.add_important_date(
                self.ada.id, self.ada.id, "Nope", 2, 30
            )
        with self.assertRaises(Invalid):
            self.store.add_important_date(
                self.ada.id, self.ada.id, "Nope", 2, 29, 2025
            )


class ImportantDateHTTPTests(TestCase):
    def setUp(self) -> None:
        self.ada, self.bea = two_people()
        self.owner = Client()
        self.owner.login(username="ada", password=PASSWORD)
        self.partner = Client()
        self.partner.login(username="bea", password=PASSWORD)
        self.store = DjangoStore()

    def _stranger(self) -> Client:
        user = User.objects.create_user("cal", "cal@example.com", PASSWORD)
        Person.objects.create(user=user, name="Cal", email="cal@example.com")
        client = Client()
        client.login(username="cal", password=PASSWORD)
        return client

    def _keeper_and_grandma(self):
        grandma = self.store.keep_person(self.ada.id, "Grandma")
        return grandma

    def test_lists_show_the_important_dates_section(self) -> None:
        mine = self.owner.get("/my-list/")
        self.assertContains(mine, "Important dates")
        self.assertContains(mine, "Add date")
        theirs = self.partner.get("/their-list/")
        self.assertContains(theirs, "Important dates")
        self.assertNotContains(mine, "giver_note")
        self.assertNotContains(mine, "claimed")

    def test_owner_adds_edits_and_deletes_own_date(self) -> None:
        added = self.owner.post(
            f"/people/{self.ada.id}/dates/add/",
            {"label": "Birthday", "month": "9", "day": "15"},
            follow=True,
        )
        self.assertContains(added, "Saved Birthday.")
        self.assertContains(added, "Birthday")
        self.assertContains(added, "15 Sep · every year")
        row = ImportantDate.objects.get(person=self.ada, label="Birthday")
        self.assertIsNone(row.year)

        edited = self.owner.post(
            f"/dates/{row.id}/edit/",
            {"label": "Ada day", "month": "10", "day": "1", "year": "2026"},
            follow=True,
        )
        self.assertContains(edited, "Saved Ada day.")
        self.assertContains(edited, "1 Oct 2026")
        row.refresh_from_db()
        self.assertEqual(row.year, 2026)

        deleted = self.owner.post(f"/dates/{row.id}/delete/", follow=True)
        self.assertContains(deleted, "Deleted Ada day.")
        self.assertFalse(ImportantDate.objects.filter(pk=row.id).exists())

    def test_partner_manages_dates_on_their_list(self) -> None:
        added = self.partner.post(
            f"/people/{self.ada.id}/dates/add/",
            {"label": "Anniversary", "month": "6", "day": "2"},
            follow=True,
        )
        self.assertContains(added, "Anniversary")
        row = ImportantDate.objects.get(person=self.ada)
        edited = self.partner.post(
            f"/dates/{row.id}/edit/",
            {"label": "Wedding", "month": "6", "day": "3"},
            follow=True,
        )
        self.assertContains(edited, "Wedding")
        deleted = self.partner.post(f"/dates/{row.id}/delete/", follow=True)
        self.assertContains(deleted, "Deleted Wedding.")
        self.assertFalse(ImportantDate.objects.filter(pk=row.id).exists())

    def test_keeper_manages_dates_for_someone_without_a_login(self) -> None:
        grandma = self._keeper_and_grandma()
        page = self.owner.get(f"/lists/{grandma.id}/")
        self.assertContains(page, "Important dates")
        added = self.owner.post(
            f"/people/{grandma.id}/dates/add/",
            {"label": "Grandma day", "month": "9", "day": "5"},
            follow=True,
        )
        self.assertContains(added, "Grandma day")
        row = ImportantDate.objects.get(person=grandma)
        self.owner.post(
            f"/dates/{row.id}/edit/",
            {"label": "Nana day", "month": "9", "day": "6"},
        )
        row.refresh_from_db()
        self.assertEqual(row.label, "Nana day")
        self.owner.post(f"/dates/{row.id}/delete/")
        self.assertFalse(ImportantDate.objects.filter(pk=row.id).exists())

    def test_stranger_is_denied_add_edit_and_delete(self) -> None:
        stranger = self._stranger()
        row = ImportantDate.objects.create(
            person=self.ada, label="Birthday", month=9, day=15
        )
        add = stranger.post(
            f"/people/{self.ada.id}/dates/add/",
            {"label": "Nope", "month": "1", "day": "1"},
        )
        self.assertEqual(add.status_code, 403)
        edit = stranger.post(
            f"/dates/{row.id}/edit/",
            {"label": "Nope", "month": "1", "day": "1"},
        )
        self.assertEqual(edit.status_code, 403)
        delete = stranger.post(f"/dates/{row.id}/delete/")
        self.assertEqual(delete.status_code, 403)
        row.refresh_from_db()
        self.assertEqual(row.label, "Birthday")
        self.assertEqual(ImportantDate.objects.filter(person=self.ada).count(), 1)

    def test_empty_label_feb_30_and_non_leap_feb_29_are_rejected(self) -> None:
        empty = self.owner.post(
            f"/people/{self.ada.id}/dates/add/",
            {"label": "   ", "month": "9", "day": "15"},
        )
        self.assertEqual(empty.status_code, 200)
        self.assertContains(empty, "Label is required")

        feb30 = self.owner.post(
            f"/people/{self.ada.id}/dates/add/",
            {"label": "Nope", "month": "2", "day": "30"},
        )
        self.assertEqual(feb30.status_code, 200)
        self.assertContains(feb30, "That date is not on the calendar")

        non_leap = self.owner.post(
            f"/people/{self.ada.id}/dates/add/",
            {"label": "Nope", "month": "2", "day": "29", "year": "2025"},
        )
        self.assertEqual(non_leap.status_code, 200)
        self.assertContains(non_leap, "not on the calendar")

        bad_month = self.owner.post(
            f"/people/{self.ada.id}/dates/add/",
            {"label": "Nope", "month": "13", "day": "1"},
        )
        self.assertEqual(bad_month.status_code, 200)
        self.assertContains(bad_month, "Month must be 1–12")

        bad_day = self.owner.post(
            f"/people/{self.ada.id}/dates/add/",
            {"label": "Nope", "month": "1", "day": "32"},
        )
        self.assertEqual(bad_day.status_code, 200)
        self.assertContains(bad_day, "Day must be 1–31")
        self.assertEqual(ImportantDate.objects.count(), 0)

    def test_recurring_and_one_off_dates_persist(self) -> None:
        self.owner.post(
            f"/people/{self.ada.id}/dates/add/",
            {"label": "Birthday", "month": "2", "day": "29"},
        )
        self.owner.post(
            f"/people/{self.ada.id}/dates/add/",
            {
                "label": "Housewarming",
                "month": "10",
                "day": "1",
                "year": "2026",
            },
        )
        recurring = ImportantDate.objects.get(label="Birthday")
        one_off = ImportantDate.objects.get(label="Housewarming")
        self.assertIsNone(recurring.year)
        self.assertEqual(one_off.year, 2026)
        page = self.owner.get("/my-list/")
        self.assertContains(page, "29 Feb · every year")
        self.assertContains(page, "1 Oct 2026")

    def test_home_countdown_follows_add_edit_and_delete(self) -> None:
        today = timezone.localdate()
        soon = today + timedelta(days=12)
        later = today + timedelta(days=20)
        added = self.owner.post(
            f"/people/{self.ada.id}/dates/add/",
            {
                "label": "Birthday",
                "month": str(soon.month),
                "day": str(soon.day),
                "year": str(soon.year),
            },
        )
        self.assertEqual(added.status_code, 302)
        home = self.partner.get("/")
        self.assertContains(home, "Birthday in 12 days")

        row = ImportantDate.objects.get(label="Birthday")
        self.partner.post(
            f"/dates/{row.id}/edit/",
            {
                "label": "Ada day",
                "month": str(later.month),
                "day": str(later.day),
                "year": str(later.year),
            },
        )
        home = self.partner.get("/")
        self.assertContains(home, "Ada day in 20 days")
        self.assertNotContains(home, "Birthday in 12 days")

        self.owner.post(f"/dates/{row.id}/delete/")
        home = self.partner.get("/")
        self.assertNotContains(home, "Ada day")
        self.assertNotContains(home, " days")

    def test_my_list_dates_do_not_reveal_a_claim(self) -> None:
        item = self.store.add_item(self.ada.id, self.ada.id, "Kettle")
        self.store.claim(self.bea.id, item.id)
        self.owner.post(
            f"/people/{self.ada.id}/dates/add/",
            {"label": "Birthday", "month": "9", "day": "15"},
        )
        page = self.owner.get("/my-list/")
        self.assertContains(page, "Birthday")
        self.assertContains(page, "Kettle")
        self.assertNotContains(page, "claimed")
        self.assertNotContains(page, "giver_note")
        claimed = Item.objects.get(pk=item.id)
        self.assertEqual(claimed.claimed_by_id, self.bea.id)
