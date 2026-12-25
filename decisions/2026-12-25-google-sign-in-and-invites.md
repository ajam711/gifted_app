# Sign in with Google, and invite links

**Context.** Issue #27: every account was made by hand, so nobody could try Gifted without Z. README and V1 listed public sign-up under "Not adding for now", and Z chose to add it. Z also chose the three rules that shape it: anyone with a Google account can join, someone can connect with several people, and accepting an invite connects both people at once.

**Decision.**
- *Google, with no new package:* the server does Google's OpenID Connect code flow with the standard library (`app/gifts/google.py`), with state, nonce and PKCE. The ID token comes straight from Google over https, and Google's documentation says its signature then doesn't need checking.
- *Who an account belongs to:* Google's permanent ID (`sub`) decides, never an email address. Accounts made by hand connect Google in Settings after a password login. Someone whose email matches one of those is told to do that, so they don't end up with a second, empty account.
- *Invites:* one random link, one person, 7 days, cancellable, at most 10 waiting. Pressing Connect uses it up. Opening it doesn't, because chat apps open links to preview them. Every dead link shows the same page.
- *Kept lists stay separate:* V1 allowed for linking a login to a kept person later. An invite doesn't do that, because it would show the person every gift saved for them.
- *Disconnecting:* either person can. Open claims between them are released, so a gift isn't held by someone who can't reach the list. The owner's pages are the same whether or not there was a claim.
- *Private notes:* with several shoppers on a list, a note is now shown only to its writer. Before, any shopper of that list would have seen it.
- *Limits:* `SIGNUPS_OPEN=0` pauses sign-ups, and 50 new accounts a day is the most.
- *Off by default:* nothing shows until both Google keys are set.

**Alternatives considered.**
- *django-allauth:* well tested and covers more providers, but it brings several packages, its own tables and email flows that Gifted doesn't use. Worth another look if a second provider or email sign-up is added.
- *google-auth or another JWT library:* checks token signatures, which this flow doesn't need.
- *Matching accounts by email:* one step less for today's accounts, but an address can change hands.
- *Approving each person who accepts:* safer when a link is forwarded, but it adds a wait. Z chose connecting at once.
- *Cloudflare Turnstile on sign-up:* the issue marks it optional. Google already checks for bots, and the daily limit covers the rest.

**Consequences.**
- People need a Google account to join.
- Gunicorn now runs 4 threads in each of its 2 workers, so a slow reply from Google or a shop doesn't hold up everyone else.
- There is a privacy page, which Google asks for. Someone has to delete an account by hand when a person asks.
- Groups (#46) can add their own tables. Access to a list still goes through `can_shop`, and an invite can later carry what it is an invite to.

Quark
