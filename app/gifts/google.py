"""Sign in with Google, using the standard library only.

This is Google's OpenID Connect flow for a web server. The browser goes to
Google and comes back with a one-time code, and the server swaps that code
for an ID token that says who signed in.

* ``state`` ties the answer to the browser that asked, ``nonce`` ties the ID
  token to this one attempt, and the PKCE verifier makes a stolen code useless.
* The ID token is read only from Google's own https reply to that swap, never
  from the browser. Google's documentation says its signature then doesn't
  need checking. Everything else in it is checked here.
* ``sub`` is the only thing that identifies someone. An email address can
  change hands, so it never decides which account to open.
* The access token Google also sends is thrown away. From the ID token, Gifted
  reads and keeps ``sub``, the email address and a name.

Nothing here knows about accounts, lists or gifts.
"""

import base64
import hashlib
import json
import secrets
import time
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from django.conf import settings

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"

SECONDS = 8
ATTEMPT_SECONDS = 600
_MAX_REPLY_BYTES = 100_000
_CLOCK_SKEW = 60
_ISSUERS = {"https://accounts.google.com", "accounts.google.com"}


class GoogleError(Exception):
    """The sign-in didn't finish. The text is for the log, not for people."""


@dataclass(frozen=True, slots=True)
class GoogleIdentity:
    """Who Google says signed in. ``email`` is one Google has verified."""

    sub: str
    email: str
    name: str


class _NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def enabled() -> bool:
    """Off until both keys are set, so a copy without them works as before."""

    return bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET)


def new_attempt() -> dict:
    """What to remember in the session while someone is over at Google."""

    return {
        "state": secrets.token_urlsafe(32),
        "nonce": secrets.token_urlsafe(32),
        "verifier": secrets.token_urlsafe(48),
        "started": int(time.time()),
    }


def sign_in_url(attempt: dict, redirect_uri: str) -> str:
    digest = hashlib.sha256(attempt["verifier"].encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    query = {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": attempt["state"],
        "nonce": attempt["nonce"],
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "prompt": "select_account",
    }
    return f"{AUTH_URL}?{urlencode(query)}"


def identity_from_code(code: str, attempt: dict, redirect_uri: str) -> GoogleIdentity:
    """Swap the one-time code for the person who signed in."""

    reply = _post(
        TOKEN_URL,
        {
            "code": code,
            "client_id": settings.GOOGLE_CLIENT_ID,
            "client_secret": settings.GOOGLE_CLIENT_SECRET,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
            "code_verifier": attempt["verifier"],
        },
    )
    return read_id_token(reply.get("id_token"), attempt["nonce"])


def read_id_token(token, nonce: str) -> GoogleIdentity:
    """Check an ID token that came straight from Google, then read it."""

    if not isinstance(token, str) or token.count(".") != 2:
        raise GoogleError("no ID token in the reply")
    body = token.split(".")[1]
    try:
        claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    except ValueError:
        raise GoogleError("unreadable ID token") from None
    if not isinstance(claims, dict):
        raise GoogleError("unreadable ID token")

    if claims.get("iss") not in _ISSUERS:
        raise GoogleError("ID token has another issuer")
    if claims.get("aud") != settings.GOOGLE_CLIENT_ID:
        raise GoogleError("ID token is for another app")
    expires = claims.get("exp")
    if not isinstance(expires, int | float) or expires < time.time() - _CLOCK_SKEW:
        raise GoogleError("ID token has expired")
    if not secrets.compare_digest(str(claims.get("nonce") or "").encode(), nonce.encode()):
        raise GoogleError("ID token is from another attempt")
    sub = claims.get("sub")
    if not isinstance(sub, str) or not 0 < len(sub) <= 255:
        raise GoogleError("ID token names nobody")
    email = claims.get("email")
    if not isinstance(email, str) or claims.get("email_verified") is not True:
        raise GoogleError("Google hasn't verified the email address")
    name = claims.get("given_name") or claims.get("name") or email.split("@")[0]
    return GoogleIdentity(sub=sub, email=email.strip(), name=str(name).strip())


def _post(url: str, fields: dict) -> dict:
    request = Request(
        url,
        data=urlencode(fields).encode(),
        headers={"Accept": "application/json"},
    )
    try:
        with build_opener(_NoRedirects).open(request, timeout=SECONDS) as response:
            body = response.read(_MAX_REPLY_BYTES)
    except HTTPError as error:
        # Google's short error name only. The reply can hold details of the
        # request, so the rest stays out of the log.
        raise GoogleError(f"Google answered {error.code} {_error_name(error)}") from None
    except (URLError, OSError) as error:
        raise GoogleError(f"couldn't reach Google: {type(error).__name__}") from None
    try:
        reply = json.loads(body)
    except ValueError:
        raise GoogleError("unreadable reply") from None
    if not isinstance(reply, dict):
        raise GoogleError("unreadable reply")
    return reply


def _error_name(error: HTTPError) -> str:
    try:
        name = json.loads(error.read(_MAX_REPLY_BYTES)).get("error", "")
    except (ValueError, OSError, AttributeError):
        return ""
    name = str(name)
    return name if name.replace("_", "").isalnum() and len(name) <= 40 else ""
