"""Invite links: one link connects one person, once.

A link is live until someone accepts it, its owner cancels it, or seven days
pass. Every other link looks the same to whoever opens it, so an old or
made-up one tells a stranger nothing, not even whose it was. A live link shows
the sender's name and nothing from their list.

Opening a link changes nothing, because chat apps open links to preview them.
Only pressing Connect uses it up.
"""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from domain import Invalid, NotFound
from gifts.models import Connection, Invite, Person
from gifts.store import DjangoStore

DAYS = 7
MAX_OPEN = 10


def _live():
    return Invite.objects.filter(
        accepted_at=None,
        cancelled_at=None,
        expires_at__gt=timezone.now(),
        created_by__user__is_active=True,
    )


def open_invites(person: Person) -> list[Invite]:
    return list(_live().filter(created_by=person).order_by("created_at", "id"))


def create(person: Person) -> Invite:
    if _live().filter(created_by=person).count() >= MAX_OPEN:
        raise Invalid(
            f"You have {MAX_OPEN} invite links waiting. Cancel one to make another."
        )
    now = timezone.now()
    return Invite.objects.create(
        created_by=person, created_at=now, expires_at=now + timedelta(days=DAYS)
    )


def cancel(person: Person, invite_id: int) -> None:
    """Only the sender can. Someone else's invite is ``NotFound``."""

    if not (
        _live()
        .filter(pk=invite_id, created_by=person)
        .update(cancelled_at=timezone.now())
    ):
        raise NotFound()


def find(token: str) -> Invite:
    """The live invite for a link. Anything else is ``NotFound``."""

    invite = _live().select_related("created_by").filter(token=token).first()
    if invite is None:
        raise NotFound()
    return invite


def accept(token: str, person: Person) -> Person:
    """Connect ``person`` to the sender and use the link up.

    Two people pressing at once can't both get in: the update below only
    matches a link nobody has used, and only one of them can make it.
    """

    invite = find(token)
    sender = invite.created_by
    if sender.id == person.id:
        raise Invalid()
    with transaction.atomic():
        if not _live().filter(pk=invite.pk).update(
            accepted_at=timezone.now(), accepted_by=person
        ):
            raise NotFound()
        DjangoStore().connect(sender.id, person.id)
    return sender


def connected_people(person: Person) -> list[Person]:
    """People on the app this person shares lists with. Kept lists are not here."""

    ids = DjangoStore().partner_ids(person.id)
    return list(Person.objects.filter(id__in=ids, user__isnull=False).order_by("name", "id"))


def already_connected(person: Person, other: Person) -> bool:
    low, high = sorted((person.id, other.id))
    return Connection.objects.filter(person_a_id=low, person_b_id=high).exists()
