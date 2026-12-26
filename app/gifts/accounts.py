"""Accounts people make themselves, and the Google account behind each one.

Which account opens is decided by ``GoogleAccount.sub`` alone. Someone whose
account was made by hand logs in with their password first and connects Google
in Settings. A matching email address never connects the two by itself.
"""

import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.utils import timezone

from domain.store import PERSON_NAME_MAX_LENGTH
from gifts.google import GoogleIdentity
from gifts.models import GoogleAccount, Person

# Far above what a beta needs. It stops a script from filling the database.
NEW_ACCOUNTS_A_DAY = 50

# One line in the server's log for each new account, so they can be counted. It
# says nothing about the person. The daily count looks for these exact words.
NEW_ACCOUNT_LINE = "New account made with Google."


class AccountRefused(Exception):
    """No account was opened or connected. The text is shown to the person."""


def user_for_google(identity: GoogleIdentity):
    """``(user, is_new)`` for someone back from Google. Makes a new account."""

    account = _account(identity)
    if account is not None:
        return account.user, False
    _refuse_a_second_account(identity)
    if not settings.SIGNUPS_OPEN:
        raise AccountRefused("Gifted isn't taking new sign-ups right now.")
    day_ago = timezone.now() - timedelta(days=1)
    if GoogleAccount.objects.filter(created_at__gt=day_ago).count() >= NEW_ACCOUNTS_A_DAY:
        raise AccountRefused("Gifted has had a lot of sign-ups today. Try again tomorrow.")
    try:
        with transaction.atomic():
            user = _create(identity)
    except IntegrityError:
        # The same person pressed twice, and the other request got there first.
        account = _account(identity)
        if account is None:
            raise
        return account.user, False
    # Printed, like the backup's lines: with no LOGGING in settings, Python shows
    # warnings only, and this isn't one.
    print(NEW_ACCOUNT_LINE, flush=True)
    return user, True


def connect_google(user, identity: GoogleIdentity) -> None:
    """Let someone who is logged in use Google from now on."""

    taken = AccountRefused("That Google account is already used by another Gifted account.")
    account = _account(identity)
    if account is not None:
        if account.user_id != user.pk:
            raise taken
        return
    if GoogleAccount.objects.filter(user=user).exists():
        raise AccountRefused("Your account is already connected to a different Google account.")
    try:
        with transaction.atomic():
            GoogleAccount.objects.create(
                user=user,
                sub=identity.sub,
                email=identity.email,
                created_at=timezone.now(),
            )
    except IntegrityError:
        raise taken from None


def _account(identity: GoogleIdentity) -> GoogleAccount | None:
    return (
        GoogleAccount.objects.select_related("user").filter(sub=identity.sub).first()
    )


def _refuse_a_second_account(identity: GoogleIdentity) -> None:
    """Point someone with a password account at it, instead of starting an empty one.

    Google has just confirmed that this address is theirs, so this tells
    nobody else that the account exists. A list kept for someone who isn't on
    the app is not an account, and nothing here mentions one.
    """

    if (
        get_user_model()
        .objects.filter(email__iexact=identity.email, google_account=None)
        .exists()
    ):
        raise AccountRefused(
            "You already have a Gifted account. Log in with your password, "
            "then choose Connect Google in Settings."
        )


def _create(identity: GoogleIdentity):
    """The login, the person and the Google link. All three or none."""

    name = identity.name[:PERSON_NAME_MAX_LENGTH].strip() or "Someone"
    user = get_user_model().objects.create_user(
        username=f"google-{secrets.token_hex(8)}",
        email=identity.email,
        first_name=name,
    )
    GoogleAccount.objects.create(
        user=user,
        sub=identity.sub,
        email=identity.email,
        created_at=timezone.now(),
    )
    Person.objects.create(user=user, name=name, email=identity.email)
    return user
