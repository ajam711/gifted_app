"""The four domain tables, persisted, and what is kept beside them.

Beside them: photos, invites, and which Google account opens which login.

No ``List`` table: a list is ``Item.owner_id == viewer``.
No ``Claim`` table, no ``Reaction`` table, no stored ``status``.
Auth lives on ``django.contrib.auth.User``; ``Person`` has no password.
"""

import secrets
from typing import ClassVar

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q


class Person(models.Model):
    """Someone who can own a list. ``user`` null means no login.

    A login can be linked later by setting ``user``. That is an update
    of this nullable column, not a data migration.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="person",
        null=True,
        blank=True,
    )
    name = models.CharField(max_length=100)
    email = models.EmailField(blank=True)
    # Set when someone starts a list for this person. Null on people who
    # already use the app, so a partner is not treated as a keeper.
    # SET_NULL: removing the keeper does not delete this person.
    kept_by = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="kept_people",
    )

    def __str__(self) -> str:
        return self.name


class Connection(models.Model):
    """One row per pair. Every partner lookup goes through here."""

    person_a = models.ForeignKey(
        Person, on_delete=models.CASCADE, related_name="+"
    )
    person_b = models.ForeignKey(
        Person, on_delete=models.CASCADE, related_name="+"
    )
    created_at = models.DateTimeField()

    class Meta:
        constraints: ClassVar[list] = [
            models.CheckConstraint(
                condition=Q(person_a_id__lt=F("person_b_id")),
                name="connection_person_a_lt_b",
            ),
            models.UniqueConstraint(
                fields=["person_a", "person_b"],
                name="connection_unique_pair",
            ),
        ]

    def clean(self):
        super().clean()
        self._one_keeper_for_someone_without_a_login()

    def save(self, *args, **kwargs):
        self._one_keeper_for_someone_without_a_login()
        super().save(*args, **kwargs)

    def _one_keeper_for_someone_without_a_login(self) -> None:
        """A person with no login has one connection: their keeper."""

        if self.person_a_id is None or self.person_b_id is None:
            return
        for person in Person.objects.filter(
            id__in=[self.person_a_id, self.person_b_id], user__isnull=True
        ):
            existing = Connection.objects.filter(
                Q(person_a_id=person.id) | Q(person_b_id=person.id)
            )
            if self.pk:
                existing = existing.exclude(pk=self.pk)
            if existing.exists():
                raise ValidationError(
                    "Someone who isn't on the app can have only one connection."
                )

    def __str__(self) -> str:
        return f"{self.person_a} — {self.person_b}"


class ImportantDate(models.Model):
    """Recurring or one-off date. Home shows the partner's next one."""

    person = models.ForeignKey(
        Person, on_delete=models.CASCADE, related_name="important_dates"
    )
    label = models.CharField(max_length=100)
    month = models.PositiveSmallIntegerField()
    day = models.PositiveSmallIntegerField()
    year = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        constraints: ClassVar[list] = [
            models.CheckConstraint(
                condition=Q(month__gte=1) & Q(month__lte=12),
                name="importantdate_month_range",
            ),
            models.CheckConstraint(
                condition=Q(day__gte=1) & Q(day__lte=31),
                name="importantdate_day_range",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.label} ({self.person})"


class Item(models.Model):
    """One wish-list row. Claim/given columns are stored, never shown to the owner."""

    owner = models.ForeignKey(
        Person, on_delete=models.CASCADE, related_name="owned_items"
    )
    added_by = models.ForeignKey(
        Person, on_delete=models.CASCADE, related_name="added_items"
    )
    name = models.CharField(max_length=200)
    url = models.CharField(max_length=500, null=True, blank=True)
    price_text = models.CharField(max_length=100, null=True, blank=True)
    tag = models.CharField(max_length=100, null=True, blank=True)
    giver_note = models.TextField(null=True, blank=True)
    reaction = models.CharField(
        max_length=8,
        null=True,
        blank=True,
        choices=[("liked", "liked"), ("disliked", "disliked")],
    )
    reacted_at = models.DateTimeField(null=True, blank=True)
    claimed_by = models.ForeignKey(
        Person,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    claimed_at = models.DateTimeField(null=True, blank=True)
    given_at = models.DateTimeField(null=True, blank=True)
    claim_released_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)
    # Name as written. A rename does not update this column.
    received_from = models.CharField(max_length=100, null=True, blank=True)
    # Set only when the gift is recorded from a specific person's list.
    # Null on existing rows and on free text. Not backfilled by name.
    # SET_NULL keeps the recorded name if that person is removed.
    received_from_person = models.ForeignKey(
        Person,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    created_at = models.DateTimeField()
    # Which ``ItemPhoto`` picture this is, so a list can link to it without
    # loading it. Changes whenever the picture does.
    photo_key = models.CharField(max_length=32, null=True, blank=True)

    class Meta:
        constraints: ClassVar[list] = [
            models.CheckConstraint(
                condition=Q(reaction__isnull=True)
                | Q(reaction__in=["liked", "disliked"]),
                name="item_reaction_valid",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class ItemPhoto(models.Model):
    """A small JPEG of one item. See ``gifts.photos`` for what is allowed in.

    In the database rather than in files, so the nightly copy includes it and
    it goes when its item goes. In its own table, so a list never loads it.
    """

    item = models.OneToOneField(
        Item, on_delete=models.CASCADE, primary_key=True, related_name="photo"
    )
    data = models.BinaryField()

    def __str__(self) -> str:
        return f"Photo of {self.item}"


class GoogleAccount(models.Model):
    """The Google account that opens a login.

    ``sub`` is Google's permanent id for the person. The email address is
    only there to show them which Google account it is.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="google_account",
    )
    sub = models.CharField(max_length=255, unique=True)
    email = models.EmailField()
    created_at = models.DateTimeField()

    def __str__(self) -> str:
        return self.email


def new_invite_token() -> str:
    return secrets.token_urlsafe(24)


class Invite(models.Model):
    """A link that connects whoever accepts it to ``created_by``, once.

    It works until ``expires_at``, unless it is accepted or cancelled first.
    See ``gifts.invites``.
    """

    created_by = models.ForeignKey(
        Person, on_delete=models.CASCADE, related_name="invites"
    )
    token = models.CharField(max_length=64, unique=True, default=new_invite_token)
    created_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)
    accepted_by = models.ForeignKey(
        Person,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    cancelled_at = models.DateTimeField(null=True, blank=True)

    def __str__(self) -> str:
        return f"Invite from {self.created_by}"
