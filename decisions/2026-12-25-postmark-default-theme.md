# Make Postmark the default theme

Replaces the default-theme part of
[2026-12-25-swallowtail-cream-default-theme.md](2026-12-25-swallowtail-cream-default-theme.md).
The rest of that note, about Swallowtail's colors, still stands.

## Context
Swallowtail in Cream became the default earlier on December 25. Later that day Z asked to "set postmark as the default" before working on a fuller landing page, which is drawn in the default theme.

## Decision
- **Postmark** is what logged-out pages, new accounts and anyone without a saved theme see. The Airmail icon and the manifest's colors go with it.
- **Swallowtail** stays in Settings with Cream, Sky and Deep teal, and Cream is still its first color. People who picked any theme keep it.
- **Postmark's fonts** (IBM Plex Mono and IBM Plex Sans, both OFL) are now served by the app instead of Google Fonts, as Swallowtail's already were. Logged-out pages still make no requests to other sites.

## Alternatives considered
- **Keep loading the fonts from Google:** less to store, but every logged-out visitor's browser would contact Google.
- **Fall back to system fonts when logged out:** the landing page would look different from the app behind it.

## Consequences
- A saved theme that no longer exists (such as Playful Tactile) now shows Postmark. If the app already replaced it with Swallowtail or Secret Note while that was the default, that theme is what's saved, and it stays until the person picks another.
- Retro named IBM Plex Mono first in its font list without loading it. Now that the app has the font, that name is gone from Retro's list so Retro looks the way it did.
- An icon already saved to a home screen stays as it is until it's added again.

— Quark
