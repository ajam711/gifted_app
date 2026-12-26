"""Connection is the only way to find "the other person".

If these fail, some later screen will hard-code "there are two users"
and break the moment a third ``Person`` row exists.
"""

from domain.errors import Forbidden, Invalid, NotFound
from domain.tests.harness import DomainTestCase, two_people


class ConnectionTests(DomainTestCase):
    def test_canonical_order_independent_of_call_order(self) -> None:
        """Ada is 1, Bea is 2, so the stored pair is always (1, 2)."""

        store, ada, bea = two_people()
        conn = store._connections[(ada.id, bea.id)]
        self.assertEqual(conn.person_a_id, ada.id)
        self.assertEqual(conn.person_b_id, bea.id)
        self.assertLess(conn.person_a_id, conn.person_b_id)

    def test_connect_swapped_ids_still_orders_a_less_than_b(self) -> None:
        """``connect(higher, lower)`` still stores ``a < b``.

        Extra people here are *not* a groups feature. They are a way to
        call ``connect`` with reversed ids without colliding with Ada/Bea.
        """

        store, _ada, _bea = two_people()
        cal = store.add_person("Cal", "cal@example.com")
        dee = store.add_person("Dee", "dee@example.com")
        conn = store.connect(dee.id, cal.id)
        self.assertLess(conn.person_a_id, conn.person_b_id)
        self.assertEqual(conn.person_a_id, cal.id)
        self.assertEqual(conn.person_b_id, dee.id)

    def test_pair_is_unique(self) -> None:
        """Connecting Bea-Ada after Ada-Bea is the same pair → Invalid."""

        store, ada, bea = two_people()
        with self.assertRaises(Invalid):
            store.connect(bea.id, ada.id)

    def test_partner_lookup_uses_connection_not_person_count(self) -> None:
        """A third Person must not change Ada's partner, and has none."""

        store, ada, bea = two_people()
        cal = store.add_person("Cal", "cal@example.com")
        self.assertEqual(len(store._people), 3)
        self.assertEqual(store.partner_id(ada.id), bea.id)
        self.assertEqual(store.partner_id(bea.id), ada.id)
        with self.assertRaises(NotFound):
            store.partner_id(cal.id)

    def test_unconnected_person_cannot_add_to_someone_elses_list(self) -> None:
        """No connection → cannot write to that list. Forbids a silent third shopper."""

        store, ada, _bea = two_people()
        cal = store.add_person("Cal", "cal@example.com")
        with self.assertRaises(Forbidden):
            store.add_item(cal.id, ada.id, "Sneaky gift")

    def test_cannot_connect_person_to_self(self) -> None:
        store, ada, _bea = two_people()
        with self.assertRaises(Invalid):
            store.connect(ada.id, ada.id)


class DisconnectTests(DomainTestCase):
    """Ending a connection, with a third person still shopping the same list."""

    def setUp(self) -> None:
        self.store, self.ada, self.bea = two_people()
        self.cal = self.store.add_person("Cal", "cal@example.com", user_id=1003)
        self.store.connect(self.ada.id, self.cal.id)
        self.coat = self.store.add_item(self.ada.id, self.ada.id, "Coat").id
        self.mug = self.store.add_item(self.ada.id, self.ada.id, "Mug").id

    def test_either_person_can_disconnect_and_both_lose_the_list(self) -> None:
        self.store.disconnect(self.bea.id, self.ada.id)
        self.assertFalse(self.store.can_shop(self.ada.id, self.bea.id))
        self.assertFalse(self.store.can_shop(self.bea.id, self.ada.id))
        self.assertTrue(self.store.can_shop(self.cal.id, self.ada.id))

    def test_open_claims_are_let_go_and_other_claims_stay(self) -> None:
        self.store.claim(self.bea.id, self.coat)
        self.store.claim(self.cal.id, self.mug)
        self.store.disconnect(self.ada.id, self.bea.id)
        self.assertIsNone(self.store.shopper_item(self.cal.id, self.coat).claimed_by_id)
        self.assertEqual(
            self.store.shopper_item(self.cal.id, self.mug).claimed_by_id, self.cal.id
        )

    def test_a_given_gift_keeps_its_giver(self) -> None:
        self.store.claim(self.bea.id, self.coat)
        self.store.give(self.bea.id, self.coat)
        before = self.store.owner_item(self.ada.id, self.coat)
        self.store.disconnect(self.ada.id, self.bea.id)
        self.assertEqual(self.store.owner_item(self.ada.id, self.coat), before)
        self.assertEqual(before.received_from_id, self.bea.id)

    def test_the_owner_sees_the_same_list_claimed_or_not(self) -> None:
        self.store.claim(self.bea.id, self.coat)
        before = self.store.owner_items(self.ada.id)
        self.store.disconnect(self.ada.id, self.bea.id)
        self.assertEqual(self.store.owner_items(self.ada.id), before)

    def test_strangers_and_kept_people_cannot_be_disconnected(self) -> None:
        with self.assertRaises(NotFound):
            self.store.disconnect(self.bea.id, self.cal.id)
        grandma = self.store.keep_person(self.ada.id, "Grandma")
        with self.assertRaises(Invalid):
            self.store.disconnect(self.ada.id, grandma.id)


class PrivateNoteTests(DomainTestCase):
    def test_a_private_note_is_only_for_the_shopper_who_wrote_it(self) -> None:
        store, ada, bea = two_people()
        cal = store.add_person("Cal", "cal@example.com", user_id=1003)
        store.connect(ada.id, cal.id)
        item = store.add_item(bea.id, ada.id, "Coat", giver_note="hide at work")
        self.assertEqual(store.shopper_item(bea.id, item.id).giver_note, "hide at work")
        self.assertIsNone(store.shopper_item(cal.id, item.id).giver_note)
        self.assertIsNone(store.shopper_items(cal.id, ada.id)[0].giver_note)
        store.react(ada.id, item.id, "liked")
        self.assertIsNone(store.claim(cal.id, item.id).giver_note)
