"""The one rule: the owner must not observe claims.

Not in field names, not in counts, not in JSON bytes, not in error text,
not in an exception attribute. If you change projection or error
handling, this file is the one that should go red.
"""

import json
from dataclasses import asdict, fields
from datetime import date

from domain.errors import Forbidden, Invalid
from domain.tests.harness import (
    NOW,
    SHOPPER_ONLY_FIELDS,
    DomainTestCase,
    owner_payload,
    two_people,
)
from domain.views import HomeBadges, UpcomingDate


class SecrecyTests(DomainTestCase):
    def test_owner_payload_identical_before_and_after_claim(self) -> None:
        """Same ids, same count, same JSON, same byte length, same detail dict."""

        store, ada, bea = two_people()
        store.add_item(ada.id, ada.id, "One")
        store.add_item(bea.id, ada.id, "Two")
        store.react(ada.id, store.owner_items(ada.id)[1].id, "liked")
        before_list = store.owner_items(ada.id)
        before_json = owner_payload(before_list)
        before_ids = [item.id for item in before_list]
        before_detail = asdict(store.owner_item(ada.id, before_ids[0]))

        store.claim(bea.id, before_ids[0])

        after_list = store.owner_items(ada.id)
        after_json = owner_payload(after_list)
        after_ids = [item.id for item in after_list]
        after_detail = asdict(store.owner_item(ada.id, before_ids[0]))

        self.assertEqual(before_ids, after_ids)
        self.assertEqual(len(before_list), len(after_list))
        self.assertEqual(before_json, after_json)
        self.assertEqual(len(before_json.encode()), len(after_json.encode()))
        self.assertEqual(before_detail, after_detail)
        self.assertTrue(SHOPPER_ONLY_FIELDS.isdisjoint(after_detail))

    def test_give_is_the_hand_over_reveal(self) -> None:
        """Owner JSON is unchanged by the claim; give then shows it received from Bea."""

        store, ada, bea = two_people()
        view = store.add_item(ada.id, ada.id, "Scarf")
        before = owner_payload(store.owner_items(ada.id))
        store.claim(bea.id, view.id)
        self.assertEqual(before, owner_payload(store.owner_items(ada.id)))

        store.give(bea.id, view.id)
        owner = store.owner_item(ada.id, view.id)
        self.assertEqual(owner.received_at, NOW)
        self.assertEqual(owner.received_from_id, bea.id)
        self.assertIsNone(owner.received_from)
        self.assertTrue(SHOPPER_ONLY_FIELDS.isdisjoint(asdict(owner)))

    def test_receive_elsewhere_looks_the_same_claimed_or_not(self) -> None:
        """"Got it elsewhere" on a claimed item cannot tell the owner it was claimed."""

        store, ada, bea = two_people()
        open_item = store.add_item(ada.id, ada.id, "A")
        claimed_item = store.add_item(ada.id, ada.id, "A")
        store.claim(bea.id, claimed_item.id)
        a = asdict(store.receive(ada.id, open_item.id, "Grandma"))
        b = asdict(store.receive(ada.id, claimed_item.id, "Grandma"))
        a.pop("id")
        b.pop("id")
        self.assertEqual(a, b)
        self.assertIsNone(b["received_from_id"])
        listed = {item.id: asdict(item) for item in store.owner_items(ada.id)}
        listed[open_item.id].pop("id")
        listed[claimed_item.id].pop("id")
        self.assertEqual(listed[open_item.id], listed[claimed_item.id])

    def test_linked_receive_looks_the_same_claimed_or_not(self) -> None:
        """Linking a person does not tell the owner the item was claimed."""

        store, ada, bea = two_people()
        grandma = store.keep_person(ada.id, "Grandma")
        open_item = store.add_item(ada.id, ada.id, "A")
        claimed_item = store.add_item(ada.id, ada.id, "A")
        store.claim(bea.id, claimed_item.id)
        a = asdict(store.receive(ada.id, open_item.id, "Grandma", grandma.id))
        b = asdict(store.receive(ada.id, claimed_item.id, "Grandma", grandma.id))
        a.pop("id")
        b.pop("id")
        self.assertEqual(a, b)
        self.assertEqual(b["received_from_person_id"], grandma.id)
        self.assertEqual(b["received_from"], "Grandma")
        self.assertIsNone(b["received_from_id"])
        self.assertTrue(SHOPPER_ONLY_FIELDS.isdisjoint(b))

    def test_receive_refusals_are_silent(self) -> None:
        store, ada, bea = two_people()
        given_item = store.add_item(ada.id, ada.id, "Given")
        store.claim(bea.id, given_item.id)
        store.give(bea.id, given_item.id)
        for action in (
            lambda: store.receive(ada.id, given_item.id),
            lambda: store.unreceive(ada.id, given_item.id),
        ):
            with self.assertRaises(Invalid) as ctx:
                action()
            self.assert_silent(ctx.exception)

    def test_owner_view_never_has_shopper_keys(self) -> None:
        """Keys absent, not present-and-null. Shopper still sees the note."""

        store, ada, bea = two_people()
        view = store.add_item(
            bea.id,
            ada.id,
            "Hidden note",
            giver_note="do not tell Ada",
        )
        store.react(ada.id, view.id, "liked")
        store.claim(bea.id, view.id)
        payload = asdict(store.owner_item(ada.id, view.id))
        for key in SHOPPER_ONLY_FIELDS:
            self.assertNotIn(key, payload)
        shopper = asdict(store.shopper_item(bea.id, view.id))
        self.assertEqual(shopper["giver_note"], "do not tell Ada")
        self.assertEqual(shopper["claimed_by_id"], bea.id)

    def test_claim_does_not_change_owner_counts(self) -> None:
        """A claim must not drop the item from my list or change "N need you".

        The count is non-zero: a pending suggestion sits next to the liked
        item Bea claims. If the badge counted unclaimed rows, it would drop.
        """

        store, ada, bea = two_people()
        first = store.add_item(ada.id, ada.id, "A")
        store.add_item(ada.id, ada.id, "B")
        store.add_item(bea.id, ada.id, "Suggestion")
        before = len(store.owner_items(ada.id))
        before_need = store.needs_reaction_count(ada.id)
        self.assertEqual(before_need, 1)
        store.claim(bea.id, first.id)
        self.assertEqual(len(store.owner_items(ada.id)), before)
        self.assertEqual(store.needs_reaction_count(ada.id), before_need)

    def test_home_badges_identical_before_and_after_claim(self) -> None:
        """Badge payload keys, values, and byte size ignore claim state.

        "N need you" counts ``needs_reaction`` on my list. A liked item
        Bea claims, then releases, is not one of those. The date badge is
        the partner's next ``ImportantDate`` and has no claim fields.
        """

        store, ada, bea = two_people()
        on = date(2026, 9, 3)
        store.add_important_date(bea.id, bea.id, "Birthday", month=9, day=15)
        store.add_important_date(ada.id, ada.id, "Ada day", month=9, day=4)
        store.add_item(bea.id, ada.id, "Suggestion")
        store.add_item(ada.id, bea.id, "On Bea's list")
        liked = store.add_item(ada.id, ada.id, "Liked")

        def payload() -> str:
            badges = store.home_badges(ada.id, on)
            return json.dumps(
                asdict(badges),
                default=lambda value: value.isoformat(),
                sort_keys=True,
            )

        before = payload()
        self.assertEqual(store.home_badges(ada.id, on).needs_you, 1)
        self.assertEqual(store.home_badges(ada.id, on).upcoming.days, 12)
        store.claim(bea.id, liked.id)
        after_claim = payload()
        store.unclaim(bea.id, liked.id)
        after_unclaim = payload()

        self.assertEqual(before, after_claim)
        self.assertEqual(before, after_unclaim)
        self.assertEqual(len(before.encode()), len(after_claim.encode()))
        decoded = json.loads(before)
        self.assertEqual(set(decoded), {"needs_you", "upcoming"})
        self.assertTrue(SHOPPER_ONLY_FIELDS.isdisjoint(decoded["upcoming"]))
        self.assertEqual(
            {field.name for field in fields(HomeBadges)},
            {"needs_you", "upcoming"},
        )
        self.assertEqual(
            {field.name for field in fields(UpcomingDate)},
            {"label", "on", "days"},
        )

    def test_owner_claim_attempt_returns_no_item(self) -> None:
        """If claim() returned the row to the owner, secrecy is already gone."""

        store, ada, _bea = two_people()
        view = store.add_item(ada.id, ada.id, "A")
        with self.assertRaises(Forbidden) as ctx:
            result = store.claim(ada.id, view.id)
            self.fail(f"owner received {result!r}")
        self.assert_silent(ctx.exception)
        self.assertEqual(ctx.exception.args, ("Not allowed",))

    def test_edit_result_identical_claimed_or_not(self) -> None:
        """Editing a claimed item looks the same as editing any other.

        The claim stays on the row. It is not a field of the result.
        """

        store, ada, bea = two_people()
        open_item = store.add_item(
            ada.id,
            ada.id,
            "A",
            url="https://example.com/a",
            price_text="$1",
            tag="Birthday",
        )
        claimed_item = store.add_item(
            ada.id,
            ada.id,
            "A",
            url="https://example.com/a",
            price_text="$1",
            tag="Birthday",
        )
        store.claim(bea.id, claimed_item.id)
        a = asdict(
            store.edit_item(
                ada.id,
                open_item.id,
                "B",
                url="https://example.com/b",
                price_text="$2",
                tag="Xmas",
            )
        )
        b = asdict(
            store.edit_item(
                ada.id,
                claimed_item.id,
                "B",
                url="https://example.com/b",
                price_text="$2",
                tag="Xmas",
            )
        )
        a.pop("id")
        b.pop("id")
        self.assertEqual(a, b)
        self.assertTrue(SHOPPER_ONLY_FIELDS.isdisjoint(b))
        raw = store._items[claimed_item.id]
        self.assertEqual(raw.name, "B")
        self.assertEqual(raw.claimed_by_id, bea.id)
        self.assertIsNotNone(raw.claimed_at)

    def test_dislike_result_identical_claimed_or_not(self) -> None:
        """Disliking always succeeds; the owner's result cannot tell a claim was released."""

        store, ada, bea = two_people()
        open_item = store.add_item(ada.id, ada.id, "A")
        claimed_item = store.add_item(ada.id, ada.id, "A")
        store.claim(bea.id, claimed_item.id)
        a = asdict(store.react(ada.id, open_item.id, "disliked"))
        b = asdict(store.react(ada.id, claimed_item.id, "disliked"))
        a.pop("id")
        b.pop("id")
        self.assertEqual(a, b)
        self.assertTrue(SHOPPER_ONLY_FIELDS.isdisjoint(b))

    def test_owner_gets_forbidden_never_conflict(self) -> None:
        """The owner probing shopper actions gets the same silent refusal in every state."""

        store, ada, bea = two_people()
        open_item = store.add_item(ada.id, ada.id, "Open")
        claimed_item = store.add_item(ada.id, ada.id, "Claimed")
        given_item = store.add_item(ada.id, ada.id, "Given")
        store.claim(bea.id, claimed_item.id)
        store.claim(bea.id, given_item.id)
        store.give(bea.id, given_item.id)
        for action in (store.claim, store.unclaim, store.give):
            for item in (open_item, claimed_item, given_item):
                with self.subTest(action=action.__name__, item=item.name):
                    with self.assertRaises(Forbidden) as ctx:
                        action(ada.id, item.id)
                    self.assertIs(type(ctx.exception), Forbidden)
                    self.assert_silent(ctx.exception)

    def test_delete_error_does_not_reveal_claim(self) -> None:
        store, ada, bea = two_people()
        view = store.add_item(ada.id, ada.id, "A")
        store.claim(bea.id, view.id)
        with self.assertRaises(Invalid) as delete_ctx:
            store.delete(ada.id, view.id)
        with self.assertRaises(Invalid) as missing_ctx:
            store.delete(ada.id, 9999)
        self.assertEqual(str(delete_ctx.exception), str(missing_ctx.exception))
        self.assert_silent(delete_ctx.exception)

    def test_shopper_sees_claim_and_history(self) -> None:
        """Asymmetry check: shopper views differ; owner still sees all three names."""

        store, ada, bea = two_people()
        open_item = store.add_item(ada.id, ada.id, "Open")
        mine = store.add_item(ada.id, ada.id, "Mine")
        history = store.add_item(ada.id, ada.id, "History")
        store.claim(bea.id, mine.id)
        store.claim(bea.id, history.id)
        store.give(bea.id, history.id)
        by_name = {item.name: item for item in store.shopper_items(bea.id)}
        self.assertIsNone(by_name["Open"].claimed_by_id)
        self.assertEqual(by_name["Mine"].claimed_by_id, bea.id)
        self.assertIsNone(by_name["Mine"].given_at)
        self.assertIsNotNone(by_name["History"].given_at)
        self.assertEqual(store.owner_item(ada.id, open_item.id).reaction, "liked")
        owner_names = {item.name for item in store.owner_items(ada.id)}
        self.assertEqual(owner_names, {"Open", "Mine", "History"})
