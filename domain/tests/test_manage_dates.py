"""Add, edit, and delete ImportantDate rows.

The owner, or anyone ``can_shop`` allows, may manage a person's dates.
A stranger is ``Forbidden`` on every action. Calendar validation rejects
impossible days, including 29 Feb on a non-leap one-off year.
"""

from datetime import date

from domain.errors import Forbidden, Invalid, NotFound
from domain.tests.harness import DomainTestCase, two_people


class ManageImportantDateTests(DomainTestCase):
    def test_owner_adds_edits_and_deletes_own_dates(self) -> None:
        store, ada, _bea = two_people()
        saved = store.add_important_date(
            ada.id, ada.id, "  Birthday  ", month=9, day=15
        )
        self.assertEqual(saved.label, "Birthday")
        self.assertIsNone(saved.year)
        listed = store.important_dates(ada.id, ada.id)
        self.assertEqual([row.id for row in listed], [saved.id])

        edited = store.edit_important_date(
            ada.id, saved.id, "Ada day", month=10, day=1, year=2026
        )
        self.assertEqual(edited.label, "Ada day")
        self.assertEqual(edited.year, 2026)
        store.delete_important_date(ada.id, saved.id)
        self.assertEqual(store.important_dates(ada.id, ada.id), [])

    def test_partner_manages_dates_on_a_list_they_can_shop(self) -> None:
        store, ada, bea = two_people()
        saved = store.add_important_date(
            bea.id, ada.id, "Anniversary", month=6, day=2
        )
        edited = store.edit_important_date(
            bea.id, saved.id, "Wedding", month=6, day=3
        )
        self.assertEqual(edited.label, "Wedding")
        store.delete_important_date(bea.id, saved.id)
        self.assertEqual(store.important_dates(ada.id, ada.id), [])

    def test_keeper_manages_dates_for_someone_without_a_login(self) -> None:
        store, ada, _bea = two_people()
        grandma = store.keep_person(ada.id, "Grandma")
        saved = store.add_important_date(
            ada.id, grandma.id, "Grandma day", month=9, day=5
        )
        store.edit_important_date(
            ada.id, saved.id, "Nana day", month=9, day=6, year=2027
        )
        upcoming = store.next_important_date(grandma.id, on=date(2026, 9, 3))
        self.assertIsNotNone(upcoming)
        assert upcoming is not None
        self.assertEqual(upcoming.label, "Nana day")
        store.delete_important_date(ada.id, saved.id)
        self.assertIsNone(store.next_important_date(grandma.id, on=date(2026, 9, 3)))

    def test_stranger_is_denied_add_edit_and_delete(self) -> None:
        store, ada, bea = two_people()
        stranger = store.add_person("Cal", "cal@example.com", user_id=1003)
        saved = store.add_important_date(
            ada.id, ada.id, "Birthday", month=9, day=15
        )
        with self.assertRaises(Forbidden):
            store.add_important_date(
                stranger.id, ada.id, "Nope", month=1, day=1
            )
        with self.assertRaises(Forbidden):
            store.edit_important_date(
                stranger.id, saved.id, "Nope", month=1, day=1
            )
        with self.assertRaises(Forbidden):
            store.delete_important_date(stranger.id, saved.id)
        with self.assertRaises(Forbidden):
            store.important_dates(stranger.id, ada.id)
        kept = store.important_dates(ada.id, ada.id)
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0].label, "Birthday")
        self.assertTrue(store.can_shop(bea.id, ada.id))

    def test_person_without_a_login_cannot_manage_dates(self) -> None:
        store, ada, _bea = two_people()
        grandma = store.keep_person(ada.id, "Grandma")
        with self.assertRaises(Forbidden):
            store.add_important_date(
                grandma.id, grandma.id, "Birthday", month=9, day=15
            )

    def test_empty_label_is_rejected(self) -> None:
        store, ada, _bea = two_people()
        with self.assertRaises(Invalid) as ctx:
            store.add_important_date(ada.id, ada.id, "   ", month=9, day=15)
        self.assertEqual(str(ctx.exception), "Label is required")

    def test_label_respects_max_length(self) -> None:
        store, ada, _bea = two_people()
        with self.assertRaises(Invalid) as ctx:
            store.add_important_date(
                ada.id, ada.id, "x" * 101, month=9, day=15
            )
        self.assertEqual(str(ctx.exception), "Label is too long")

    def test_impossible_calendar_dates_are_rejected(self) -> None:
        store, ada, _bea = two_people()
        with self.assertRaises(Invalid):
            store.add_important_date(ada.id, ada.id, "Nope", month=2, day=30)
        with self.assertRaises(Invalid):
            store.add_important_date(ada.id, ada.id, "Nope", month=4, day=31)
        with self.assertRaises(Invalid):
            store.add_important_date(
                ada.id, ada.id, "Nope", month=2, day=29, year=2025
            )
        with self.assertRaises(Invalid):
            store.add_important_date(ada.id, ada.id, "Nope", month=0, day=1)
        with self.assertRaises(Invalid):
            store.add_important_date(ada.id, ada.id, "Nope", month=13, day=1)
        with self.assertRaises(Invalid):
            store.add_important_date(ada.id, ada.id, "Nope", month=1, day=0)
        with self.assertRaises(Invalid):
            store.add_important_date(ada.id, ada.id, "Nope", month=1, day=32)

    def test_recurring_feb_29_is_allowed(self) -> None:
        store, ada, bea = two_people()
        saved = store.add_important_date(
            ada.id, bea.id, "Leap birthday", month=2, day=29
        )
        self.assertIsNone(saved.year)
        upcoming = store.next_partner_important_date(ada.id, on=date(2026, 9, 3))
        self.assertIsNotNone(upcoming)
        assert upcoming is not None
        self.assertEqual(upcoming.on, date(2028, 2, 29))

    def test_leap_year_feb_29_one_off_is_allowed(self) -> None:
        store, ada, _bea = two_people()
        saved = store.add_important_date(
            ada.id, ada.id, "Leap day", month=2, day=29, year=2028
        )
        self.assertEqual(saved.year, 2028)

    def test_year_out_of_range_is_rejected(self) -> None:
        store, ada, _bea = two_people()
        with self.assertRaises(Invalid):
            store.add_important_date(
                ada.id, ada.id, "Nope", month=1, day=1, year=0
            )
        with self.assertRaises(Invalid):
            store.add_important_date(
                ada.id, ada.id, "Nope", month=1, day=1, year=10000
            )

    def test_home_badge_follows_add_edit_and_delete(self) -> None:
        store, ada, bea = two_people()
        self.assertIsNone(store.home_badges(ada.id, date(2026, 9, 3)).upcoming)
        saved = store.add_important_date(
            bea.id, bea.id, "Birthday", month=9, day=15
        )
        upcoming = store.home_badges(ada.id, date(2026, 9, 3)).upcoming
        self.assertIsNotNone(upcoming)
        assert upcoming is not None
        self.assertEqual(upcoming.label, "Birthday")
        self.assertEqual(upcoming.days, 12)

        store.edit_important_date(
            ada.id, saved.id, "Bea day", month=9, day=10
        )
        upcoming = store.home_badges(ada.id, date(2026, 9, 3)).upcoming
        self.assertIsNotNone(upcoming)
        assert upcoming is not None
        self.assertEqual(upcoming.label, "Bea day")
        self.assertEqual(upcoming.days, 7)

        store.delete_important_date(bea.id, saved.id)
        self.assertIsNone(store.home_badges(ada.id, date(2026, 9, 3)).upcoming)

    def test_missing_date_is_not_found(self) -> None:
        store, ada, _bea = two_people()
        with self.assertRaises(NotFound):
            store.edit_important_date(ada.id, 999, "Nope", month=1, day=1)
        with self.assertRaises(NotFound):
            store.delete_important_date(ada.id, 999)
