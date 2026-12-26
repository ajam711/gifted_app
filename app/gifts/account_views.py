"""Signing in with Google, invites, connections and the privacy page."""

import logging
import secrets
import time

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth import views as auth_views
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.cache import add_never_cache_headers
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST, require_safe

from domain import Invalid, NotFound
from gifts import google, invites
from gifts.accounts import AccountRefused, connect_google, user_for_google
from gifts.auth import person_required
from gifts.forms import LoginForm
from gifts.models import Person
from gifts.store import DjangoStore

log = logging.getLogger(__name__)

_ATTEMPT = "google-attempt"
_DIDNT_FINISH = "Signing in with Google didn't finish. Please try again."


class LoginView(auth_views.LoginView):
    """Username and password, with Google above it once Google is set up."""

    authentication_form = LoginForm

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        if google.enabled():
            # On a phone, focus opens the keyboard over the Google button.
            form.fields["username"].widget.attrs.pop("autofocus", None)
        return form

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            **kwargs,
            google_on=google.enabled(),
            signups_open=settings.SIGNUPS_OPEN,
        )


def _safe_next(request, value: str) -> str:
    """A path on this site, or nothing."""

    if value.startswith("/") and url_has_allowed_host_and_scheme(
        value, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return value
    return ""


def _go_to_google(request, *, connect_user_id: int | None = None, after: str = ""):
    if not google.enabled():
        raise Http404("Not found")
    attempt = google.new_attempt()
    request.session[_ATTEMPT] = {
        **attempt,
        "connect_user_id": connect_user_id,
        "after": after,
    }
    back = request.build_absolute_uri(reverse("google_callback"))
    return redirect(google.sign_in_url(attempt, back))


@require_POST
def google_start(request):
    """Off to Google to log in or to make an account."""

    return _go_to_google(request, after=_safe_next(request, request.POST.get("next", "")))


@person_required
@require_POST
def google_connect(request):
    """Off to Google from Settings, to add it to the account in use."""

    return _go_to_google(request, connect_user_id=request.user.pk)


@require_GET
def google_callback(request):
    """Back from Google. Every way this can fail ends on a page with a message."""

    if not google.enabled():
        raise Http404("Not found")
    # Taken out first, so an answer can only be used once.
    attempt = request.session.pop(_ATTEMPT, None)
    connecting = bool(attempt and attempt["connect_user_id"])
    failed = redirect("settings" if connecting else "login")
    if (
        not attempt
        or not 0 <= time.time() - attempt["started"] <= google.ATTEMPT_SECONDS
        or not secrets.compare_digest(
            request.GET.get("state", "").encode(), attempt["state"].encode()
        )
        # Someone else logged in, or this person logged out, along the way.
        or (connecting and attempt["connect_user_id"] != request.user.pk)
    ):
        messages.error(request, _DIDNT_FINISH)
        return failed
    code = request.GET.get("code", "")
    if not code:
        # Pressing Cancel on Google's page lands here.
        messages.error(request, _DIDNT_FINISH)
        return failed

    try:
        identity = google.identity_from_code(
            code, attempt, request.build_absolute_uri(reverse("google_callback"))
        )
    except google.GoogleError as error:
        log.warning("Google sign-in failed: %s", error)
        messages.error(request, _DIDNT_FINISH)
        return failed

    try:
        if connecting:
            connect_google(request.user, identity)
            messages.success(request, "Google is connected. You can use it to log in.")
            return redirect("settings")
        user, is_new = user_for_google(identity)
    except AccountRefused as refusal:
        messages.warning(request, str(refusal))
        return failed
    if not user.is_active:
        messages.error(request, "This account is turned off.")
        return failed

    login(request, user)
    if is_new:
        messages.success(request, f"Welcome to Gifted, {user.first_name}.")
    return redirect(attempt["after"] or "home")


def _private(response):
    """An invite page is for one reader: keep it out of caches and searches."""

    add_never_cache_headers(response)
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response


def _dead_invite(request):
    """One page for a used, cancelled, expired or made-up link. It names nobody."""

    return _private(render(request, "gifts/invite_dead.html", status=404))


def _reader(request) -> Person | None:
    if not request.user.is_authenticated:
        return None
    return Person.objects.filter(user=request.user).first()


@require_safe
def invite_page(request, token: str):
    """What someone sees when they open an invite link. Changes nothing."""

    try:
        invite = invites.find(token)
    except NotFound:
        return _dead_invite(request)
    reader = _reader(request)
    sender = invite.created_by
    return _private(
        render(
            request,
            "gifts/invite.html",
            {
                "token": token,
                "sender": sender,
                "reader": reader,
                "is_own": reader is not None and reader.id == sender.id,
                "is_connected": reader is not None
                and invites.already_connected(reader, sender),
                "google_on": google.enabled(),
            },
        )
    )


@person_required
@require_POST
def accept_invite(request, token: str):
    try:
        sender = invites.accept(token, request.person)
    except NotFound:
        return _dead_invite(request)
    except Invalid:
        # Their own link, or already connected. The page says which.
        return redirect("invite", token=token)
    messages.success(request, f"You're connected with {sender.name}.")
    return redirect("home")


def connections_context(request) -> dict:
    """The Connections part of Settings."""

    account = getattr(request.user, "google_account", None)
    return {
        "connected_people": invites.connected_people(request.person),
        "google_on": google.enabled(),
        "google_email": account.email if account else "",
        "open_invites": [
            {
                "invite": invite,
                "url": request.build_absolute_uri(
                    reverse("invite", args=[invite.token])
                ),
            }
            for invite in invites.open_invites(request.person)
        ],
        "invite_days": invites.DAYS,
    }


def _to_connections():
    return redirect(f"{reverse('settings')}#connections")


@person_required
@require_POST
def create_invite(request):
    """A new link. Needs Google, because that is how someone new gets in."""

    if not google.enabled():
        raise Http404("Not found")
    try:
        invites.create(request.person)
    except Invalid as error:
        messages.warning(request, str(error))
    else:
        messages.success(request, "Your invite link is ready to send.")
    return _to_connections()


@person_required
@require_POST
def cancel_invite(request, invite_id: int):
    try:
        invites.cancel(request.person, invite_id)
    except NotFound:
        # Accepted or expired a moment ago, or never theirs. Same words.
        messages.warning(request, "That invite link isn't waiting any more.")
    else:
        messages.success(request, "That invite link no longer works.")
    return _to_connections()


@person_required
@require_POST
def disconnect_person(request, person_id: int):
    """Stop sharing lists. The words never depend on what was claimed."""

    if not google.enabled():
        raise Http404("Not found")
    store = DjangoStore()
    try:
        store.disconnect(request.person.id, person_id)
    except (NotFound, Invalid):
        raise Http404("Not found") from None
    other = Person.objects.get(pk=person_id)
    messages.success(request, f"You and {other.name} are no longer connected.")
    return _to_connections()


@require_safe
def privacy(request):
    return render(
        request, "gifts/privacy.html", {"contact_email": settings.CONTACT_EMAIL}
    )
