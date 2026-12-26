"""Django-backed store. Same method names and view return types as InMemoryStore.

Callers receive ``OwnerItemView``, ``ShopperItemView``, or ``HomeBadges``,
never a raw ``Item``. Add-item and edit construction live in
``domain.prepare_new_item`` and ``domain.prepare_edit`` so the self-add
liked rule and the adder-only edit rule cannot drift. React uses
``domain.prepare_reaction`` so claimed refusals stay generic. Claim /
unclaim / give / receive / unreceive use the matching ``domain.prepare_*``
helpers for the same reason.

Every mutation goes through ``_mutate``: read the row, apply the domain
rule, then write only if the row is unchanged since the read. If the
other person changed it in between, the rule is re-checked against the
fresh row, so the result is always what the rules say for the current
state, never a mix of two requests.
"""

from collections.abc import Callable
from datetime import UTC, date, datetime

from django.contrib.auth import get_user_model
from django.db import transaction

from domain import (
    Forbidden,
    HomeBadges,
    Invalid,
    NotFound,
    OwnerItemView,
    ShopperItemView,
    UpcomingDate,
    can_rename_person,
    can_shop_pair,
    needs_reaction,
    prepare_claim,
    prepare_edit,
    prepare_give,
    prepare_important_date,
    prepare_new_item,
    prepare_reaction,
    prepare_receive,
    prepare_unclaim,
    prepare_unreceive,
    release_open_claim,
    soonest_upcoming,
    to_owner_view,
    to_shopper_view,
)
from domain import ImportantDate as DomainImportantDate
from domain.models import Item as DomainItem
from domain.store import PERSON_NAME_MAX_LENGTH
from gifts.models import Connection, ImportantDate, Item, ItemPhoto, Person
from gifts.photos import photo_key

# State columns a mutation can change. Claim columns stay in this list so
# an edit, which does not write them, still notices a claim that landed
# after the row was read and re-checks the rule against the fresh row.
_STATE_COLUMNS = (
    "reaction",
    "reacted_at",
    "claimed_by_id",
    "claimed_at",
    "given_at",
    "claim_released_at",
    "received_at",
    "received_from",
    "received_from_person_id",
)
# Text the adder can change. Locked the same way as state: a save writes
# only the columns that differ, and only if every lock column still
# matches the row that was read.
_CONTENT_COLUMNS = (
    "name",
    "url",
    "price_text",
    "tag",
    "giver_note",
    "photo_key",
)
_LOCK_COLUMNS = _STATE_COLUMNS + _CONTENT_COLUMNS
_MAX_ATTEMPTS = 3


def _utc_now() -> datetime:
    return datetime.now(UTC)


def domain_item(row: Item) -> DomainItem:
    """ORM row → domain dataclass so projections never see a Django model."""

    return DomainItem(
        id=row.id,
        owner_id=row.owner_id,
        added_by_id=row.added_by_id,
        name=row.name,
        url=row.url,
        price_text=row.price_text,
        tag=row.tag,
        giver_note=row.giver_note,
        reaction=row.reaction,
        reacted_at=row.reacted_at,
        claimed_by_id=row.claimed_by_id,
        claimed_at=row.claimed_at,
        given_at=row.given_at,
        claim_released_at=row.claim_released_at,
        received_at=row.received_at,
        received_from=row.received_from,
        received_from_person_id=row.received_from_person_id,
        created_at=row.created_at,
        photo_key=row.photo_key,
    )


class DjangoStore:
    """Product mutations against SQLite. Partner always means Connection."""

    def __init__(self, now: Callable[[], datetime] | None = None) -> None:
        self._now = now or _utc_now

    def partner_ids(self, person_id: int) -> list[int]:
        """Everyone connected to this person, via ``Connection`` only."""

        self._require_person(person_id)
        ids = set(
            Connection.objects.filter(person_a_id=person_id).values_list(
                "person_b_id", flat=True
            )
        )
        ids.update(
            Connection.objects.filter(person_b_id=person_id).values_list(
                "person_a_id", flat=True
            )
        )
        return sorted(ids)

    def partner_id(self, person_id: int) -> int:
        """The other person when there is exactly one connection."""

        partners = self.partner_ids(person_id)
        if len(partners) != 1:
            raise NotFound()
        return partners[0]

    def can_shop(self, actor_id: int, owner_id: int) -> bool:
        """Shopper permission for every shopper action. See ``can_shop_pair``."""

        actor = self._require_person(actor_id)
        owner = self._require_person(owner_id)
        return can_shop_pair(
            actor_id=actor.id,
            owner_id=owner.id,
            actor_has_login=actor.user_id is not None,
            connected=self._is_partner(actor.id, owner.id),
        )

    def keep_person(self, actor_id: int, name: str, email: str = "") -> Person:
        """A private list for someone who is not on the app."""

        actor = self._require_person(actor_id)
        if actor.user_id is None:
            raise Forbidden()
        cleaned = name.strip()
        if not cleaned:
            raise Invalid("Name is required")
        if len(cleaned) > PERSON_NAME_MAX_LENGTH:
            raise Invalid()
        person = Person.objects.create(
            name=cleaned, email=email.strip(), user=None, kept_by=actor
        )
        low, high = (actor, person) if actor.id < person.id else (person, actor)
        Connection.objects.create(
            person_a=low, person_b=high, created_at=self._now()
        )
        return person

    def connect(self, person_id: int, other_id: int) -> None:
        """Connect two people on the app. Both must have a login.

        Not used for a kept list: ``keep_person`` makes that connection.
        """

        people = [self._require_person(person_id), self._require_person(other_id)]
        if person_id == other_id or any(p.user_id is None for p in people):
            raise Invalid()
        if self._is_partner(person_id, other_id):
            raise Invalid()
        low, high = sorted(people, key=lambda person: person.id)
        Connection.objects.create(
            person_a=low, person_b=high, created_at=self._now()
        )

    def disconnect(self, actor_id: int, other_id: int) -> None:
        """End a connection between two people on the app. Either can.

        Same rule as ``InMemoryStore.disconnect``: claims they hold for each
        other are let go, and nothing either of them sees on their own list
        changes.
        """

        actor = self._require_person(actor_id)
        other = self._require_person(other_id)
        if not self._is_partner(actor_id, other_id):
            raise NotFound()
        if actor.user_id is None or other.user_id is None:
            raise Invalid()
        with transaction.atomic():
            Connection.objects.filter(
                person_a_id=min(actor_id, other_id),
                person_b_id=max(actor_id, other_id),
            ).delete()
            for owner_id, claimer_id in ((actor_id, other_id), (other_id, actor_id)):
                held = Item.objects.filter(
                    owner_id=owner_id, claimed_by_id=claimer_id, given_at=None
                ).values_list("id", flat=True)
                for item_id in list(held):
                    self._mutate(
                        item_id,
                        lambda item, claimer_id=claimer_id: release_open_claim(
                            item, claimer_id
                        ),
                    )

    def link_login(self, person_id: int, user_id: int) -> Person:
        """Attach an auth user. One-to-one, and an update of a nullable column."""

        person = self._require_person(person_id)
        if person.user_id == user_id:
            return person
        if person.user_id is not None or Person.objects.filter(user_id=user_id).exists():
            raise Invalid()
        person.user_id = user_id
        person.save(update_fields=["user"])
        return person

    def can_rename(self, actor_id: int, person_id: int) -> bool:
        """See ``can_rename_person``. Missing people are ``NotFound``."""

        actor = self._require_person(actor_id)
        person = self._require_person(person_id)
        shops = False
        if actor.id != person.id:
            shops = self.can_shop(actor.id, person.id)
        return can_rename_person(
            actor_id=actor.id,
            person_id=person.id,
            actor_has_login=actor.user_id is not None,
            person_has_login=person.user_id is not None,
            kept_by_id=person.kept_by_id,
            actor_can_shop=shops,
        )

    def rename_person(self, actor_id: int, person_id: int, name: str) -> Person:
        """Change a display name. Does not read or write any gift.

        When this person has a login, ``User.first_name`` is updated too,
        so admin stays in step with the name the app shows. Gift rows,
        including ``received_from``, are left as recorded.
        """

        if not self.can_rename(actor_id, person_id):
            raise Forbidden()
        cleaned = name.strip()
        if not cleaned:
            raise Invalid("Name is required")
        if len(cleaned) > PERSON_NAME_MAX_LENGTH:
            raise Invalid("Name is too long")
        person = self._require_person(person_id)
        person.name = cleaned
        person.save(update_fields=["name"])
        if person.user_id is not None:
            get_user_model().objects.filter(pk=person.user_id).update(
                first_name=cleaned
            )
        return person

    def add_item(
        self,
        actor_id: int,
        owner_id: int,
        name: str,
        *,
        url: str | None = None,
        price_text: str | None = None,
        tag: str | None = None,
        giver_note: str | None = None,
        photo: bytes | None = None,
    ) -> OwnerItemView | ShopperItemView:
        actor = self._require_person(actor_id)
        owner = self._require_person(owner_id)
        if actor.user_id is None:
            raise Forbidden()
        if owner_id != actor_id and not self.can_shop(actor_id, owner_id):
            raise Forbidden()
        fields = prepare_new_item(
            actor_id,
            owner_id,
            name,
            self._now(),
            url=url,
            price_text=price_text,
            tag=tag,
            giver_note=giver_note,
            photo_key=photo_key(photo) if photo else None,
            owner_has_login=owner.user_id is not None,
        )
        with transaction.atomic():
            row = Item.objects.create(**fields)
            if photo:
                ItemPhoto.objects.create(item=row, data=photo)
        item = domain_item(row)
        if actor_id == owner_id:
            return to_owner_view(item)
        return to_shopper_view(item, actor_id)

    def edit_item(
        self,
        actor_id: int,
        item_id: int,
        name: str,
        *,
        url: str | None = None,
        price_text: str | None = None,
        tag: str | None = None,
        giver_note: str | None = None,
        update_giver_note: bool = False,
        photo: bytes | None = None,
        remove_photo: bool = False,
    ) -> OwnerItemView | ShopperItemView:
        """Edit an item the actor added. Owner result has no claim fields.

        ``photo`` replaces the picture and ``remove_photo`` takes it away.
        With neither, it stays.
        """

        self._require_person(actor_id)

        def rule(item: DomainItem) -> DomainItem:
            return prepare_edit(
                item,
                actor_id,
                name,
                actor_can_shop=self.can_shop(actor_id, item.owner_id),
                url=url,
                price_text=price_text,
                tag=tag,
                giver_note=giver_note,
                update_giver_note=update_giver_note,
                photo_key=photo_key(photo) if photo else None,
                update_photo=bool(photo) or remove_photo,
            )

        if photo or remove_photo:
            # The item and its picture change together or not at all.
            with transaction.atomic():
                updated = self._mutate(item_id, rule)
                if photo:
                    ItemPhoto.objects.update_or_create(
                        item_id=item_id, defaults={"data": photo}
                    )
                else:
                    ItemPhoto.objects.filter(item_id=item_id).delete()
        else:
            updated = self._mutate(item_id, rule)
        if actor_id == updated.owner_id:
            return to_owner_view(updated)
        return to_shopper_view(updated, actor_id)

    def react(self, actor_id: int, item_id: int, reaction: str) -> OwnerItemView:
        def rule(item):
            owner = self._require_person(item.owner_id)
            # Nobody reacts on a list whose owner has no login. Same
            # Forbidden whether or not the row is claimed.
            if owner.user_id is None:
                raise Forbidden()
            return prepare_reaction(item, actor_id, reaction, self._now())

        updated = self._mutate(item_id, rule)
        return to_owner_view(updated)

    def claim(self, actor_id: int, item_id: int) -> ShopperItemView:
        updated = self._mutate(
            item_id,
            lambda item: prepare_claim(
                item,
                actor_id,
                self.can_shop(actor_id, item.owner_id),
                self._now(),
            ),
        )
        return to_shopper_view(updated, actor_id)

    def unclaim(self, actor_id: int, item_id: int) -> ShopperItemView:
        updated = self._mutate(
            item_id,
            lambda item: prepare_unclaim(
                item, actor_id, self.can_shop(actor_id, item.owner_id)
            ),
        )
        return to_shopper_view(updated, actor_id)

    def give(self, actor_id: int, item_id: int) -> ShopperItemView:
        updated = self._mutate(
            item_id,
            lambda item: prepare_give(
                item,
                actor_id,
                self.can_shop(actor_id, item.owner_id),
                self._now(),
            ),
        )
        return to_shopper_view(updated, actor_id)

    def receive(
        self,
        actor_id: int,
        item_id: int,
        received_from: str | None = None,
        received_from_person_id: int | None = None,
    ) -> OwnerItemView:
        """Owner got it from someone else. Same response, claimed or not.

        ``received_from_person_id`` links a person the actor can shop.
        Free text is not matched to anyone.
        """

        def rule(item):
            if item.owner_id == actor_id and received_from_person_id is not None:
                self._require_person(received_from_person_id)
                if not self.can_shop(actor_id, received_from_person_id):
                    raise Forbidden()
            return prepare_receive(
                item,
                actor_id,
                received_from,
                self._now(),
                received_from_person_id=received_from_person_id,
            )

        updated = self._mutate(item_id, rule)
        return to_owner_view(updated)

    def unreceive(self, actor_id: int, item_id: int) -> OwnerItemView:
        """Owner undoes a "got it elsewhere"."""

        updated = self._mutate(
            item_id, lambda item: prepare_unreceive(item, actor_id)
        )
        return to_owner_view(updated)

    def delete(self, actor_id: int, item_id: int) -> None:
        """Owner with a login, or the keeper of a no-login list.

        Same ``Invalid()`` for missing, not allowed, and a claimed item
        on a login owner's list, so that refusal does not reveal a claim.
        """

        try:
            row = Item.objects.select_related("owner").get(pk=item_id)
        except Item.DoesNotExist:
            raise Invalid() from None
        if not self._may_delete(actor_id, row):
            raise Invalid()
        row.delete()

    def _may_delete(self, actor_id: int, row: Item) -> bool:
        owner = row.owner
        if owner.user_id is None:
            try:
                return self.can_shop(actor_id, owner.id)
            except NotFound:
                return False
        return owner.id == actor_id and row.claimed_by_id is None

    def owner_item(self, actor_id: int, item_id: int) -> OwnerItemView:
        """Item detail for the owner. Someone else's item is ``NotFound``."""

        row = self._require_item_row(item_id)
        if row.owner_id != actor_id:
            raise NotFound()
        return to_owner_view(domain_item(row))

    def shopper_item(self, actor_id: int, item_id: int) -> ShopperItemView:
        """One item on a list this actor can shop. Anything else is ``NotFound``."""

        row = self._require_item_row(item_id)
        if not self.can_shop(actor_id, row.owner_id):
            raise NotFound()
        return to_shopper_view(domain_item(row), actor_id)

    def item_photo(self, actor_id: int, item_id: int, key: str) -> bytes:
        """An item's picture, for its owner and anyone who can shop the list.

        Everyone else, a missing item and an old key are all ``NotFound``.
        """

        row = self._require_item_row(item_id)
        if row.owner_id != actor_id and not self.can_shop(actor_id, row.owner_id):
            raise NotFound()
        if row.photo_key != key:
            raise NotFound()
        try:
            return bytes(ItemPhoto.objects.get(item_id=item_id).data)
        except ItemPhoto.DoesNotExist:
            raise NotFound() from None

    def owner_items(self, actor_id: int) -> list[OwnerItemView]:
        self._require_person(actor_id)
        rows = Item.objects.filter(owner_id=actor_id).order_by("created_at", "id")
        return [to_owner_view(domain_item(row)) for row in rows]

    def shopper_items(
        self, actor_id: int, owner_id: int | None = None
    ) -> list[ShopperItemView]:
        """A list this actor can shop. Omit ``owner_id`` when there is exactly one."""

        if owner_id is None:
            owner_id = self.partner_id(actor_id)
        elif not self.can_shop(actor_id, owner_id):
            raise NotFound()
        rows = Item.objects.filter(owner_id=owner_id).order_by("created_at", "id")
        return [to_shopper_view(domain_item(row), actor_id) for row in rows]

    def needs_reaction_count(self, owner_id: int) -> int:
        """Home badge: "N need you" — pending suggestions on *my* list.

        The predicate is ``needs_reaction``, which does not read claim
        columns. The return value is the count alone.
        """

        self._require_person(owner_id)
        return sum(
            1
            for row in Item.objects.filter(owner_id=owner_id)
            if needs_reaction(domain_item(row))
        )

    def can_manage_dates(self, actor_id: int, person_id: int) -> bool:
        """Own dates, or dates of someone this actor can shop."""

        actor = self._require_person(actor_id)
        self._require_person(person_id)
        if actor.user_id is None:
            return False
        return actor_id == person_id or self.can_shop(actor_id, person_id)

    def add_important_date(
        self,
        actor_id: int,
        person_id: int,
        label: str,
        month: int,
        day: int,
        year: int | None = None,
    ) -> DomainImportantDate:
        """Attach a badge date. Actor is the owner, or someone who can shop."""

        self._require_date_manager(actor_id, person_id)
        fields = prepare_important_date(label, month, day, year)
        row = ImportantDate.objects.create(person_id=person_id, **fields)
        return self._domain_date(row)

    def edit_important_date(
        self,
        actor_id: int,
        date_id: int,
        label: str,
        month: int,
        day: int,
        year: int | None = None,
    ) -> DomainImportantDate:
        """Replace the label and calendar fields of one date."""

        row = self._require_date_row(date_id)
        self._require_date_manager(actor_id, row.person_id)
        fields = prepare_important_date(label, month, day, year)
        for column, value in fields.items():
            setattr(row, column, value)
        row.save(update_fields=list(fields))
        return self._domain_date(row)

    def delete_important_date(self, actor_id: int, date_id: int) -> None:
        """Remove one date the actor is allowed to manage."""

        row = self._require_date_row(date_id)
        self._require_date_manager(actor_id, row.person_id)
        row.delete()

    def important_dates(
        self, actor_id: int, person_id: int
    ) -> list[DomainImportantDate]:
        """Dates for one person, for a viewer who may manage them."""

        self._require_date_manager(actor_id, person_id)
        rows = ImportantDate.objects.filter(person_id=person_id).order_by(
            "month", "day", "id"
        )
        return [self._domain_date(row) for row in rows]

    def next_partner_important_date(
        self, viewer_id: int, on: date
    ) -> UpcomingDate | None:
        """Soonest upcoming date among people this viewer is connected to."""

        partners = self.partner_ids(viewer_id)
        if not partners:
            raise NotFound()
        return soonest_upcoming(self._date_records(partners), on)

    def next_important_date(self, person_id: int, on: date) -> UpcomingDate | None:
        """Soonest upcoming date for one person. The caller already chose them."""

        self._require_person(person_id)
        return soonest_upcoming(self._date_records([person_id]), on)

    def home_badges(self, viewer_id: int, on: date) -> HomeBadges:
        """Owner Home payload. No connection means no date badge."""

        upcoming = None
        if self.partner_ids(viewer_id):
            upcoming = self.next_partner_important_date(viewer_id, on)
        return HomeBadges(
            needs_you=self.needs_reaction_count(viewer_id),
            upcoming=upcoming,
        )

    def _date_records(self, person_ids: list[int]) -> list[DomainImportantDate]:
        return [
            self._domain_date(row)
            for row in ImportantDate.objects.filter(person_id__in=person_ids).order_by(
                "id"
            )
        ]

    def _domain_date(self, row: ImportantDate) -> DomainImportantDate:
        return DomainImportantDate(
            id=row.id,
            person_id=row.person_id,
            label=row.label,
            month=row.month,
            day=row.day,
            year=row.year,
        )

    def _require_person(self, person_id: int) -> Person:
        try:
            return Person.objects.get(pk=person_id)
        except Person.DoesNotExist:
            raise NotFound() from None

    def _require_date_row(self, date_id: int) -> ImportantDate:
        try:
            return ImportantDate.objects.get(pk=date_id)
        except ImportantDate.DoesNotExist:
            raise NotFound() from None

    def _require_date_manager(self, actor_id: int, person_id: int) -> None:
        if not self.can_manage_dates(actor_id, person_id):
            raise Forbidden()

    def _require_item_row(self, item_id: int) -> Item:
        try:
            return Item.objects.get(pk=item_id)
        except Item.DoesNotExist:
            raise NotFound() from None

    def _mutate(
        self, item_id: int, rule: Callable[[DomainItem], DomainItem]
    ) -> DomainItem:
        """Read, apply ``rule``, write if unchanged; re-read and retry if not.

        ``rule`` raises the domain refusal for the state it is given, so
        a retry against the fresh row turns a race into the right answer
        (e.g. a claim that lost to a dislike becomes ``Conflict("disliked")``).
        After ``_MAX_ATTEMPTS`` losses in a row, give up with ``Invalid()``.
        """

        for _attempt in range(_MAX_ATTEMPTS):
            row = self._require_item_row(item_id)
            updated = rule(domain_item(row))
            read = {column: getattr(row, column) for column in _LOCK_COLUMNS}
            changes = {
                column: getattr(updated, column)
                for column in _LOCK_COLUMNS
                if getattr(updated, column) != read[column]
            }
            locked = Item.objects.filter(pk=row.pk, **read)
            if not changes:
                if locked.exists():
                    return updated
                continue
            if locked.update(**changes) == 1:
                return updated
        raise Invalid()

    def _is_partner(self, person_id: int, other_id: int) -> bool:
        if person_id == other_id:
            return False
        a, b = (
            (person_id, other_id) if person_id < other_id else (other_id, person_id)
        )
        return Connection.objects.filter(person_a_id=a, person_b_id=b).exists()
