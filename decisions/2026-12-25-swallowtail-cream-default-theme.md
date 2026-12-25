# Make Swallowtail in Cream the default theme

Replaces the default-theme part of
[2026-12-24-secret-note-default-theme.md](2026-12-24-secret-note-default-theme.md),
and its line that keeps Oxblood and Plum. The rest of that note still stands.

## Context
Z thought Swallowtail in Oxblood was too much for a default, and wants the design to say what kind of app Gifted is. Five new Swallowtail palettes were mocked up beside Oxblood, Plum and Deep teal. On December 25 Z picked Cream and Sky to replace Oxblood and Plum, and Swallowtail in Cream as the default for all of Gifted.

## Decision
- **Swallowtail in Cream** is what logged-out pages, new accounts and anyone without a saved theme see. The home screen icon and the manifest's colors go with it.
- Swallowtail's colors are **Cream** (default), **Sky** and **Deep teal**. Oxblood and Plum are gone from Settings, CSS, JS and the icons. A saved Oxblood or Plum shows Cream.
- **Secret Note** stays in Settings, and people who picked it keep it. A saved Playful Tactile, which no longer exists, shows the default.

## Alternatives considered
- **Keep Secret Note as the default:** calm, but it reads as a letter more than a gift.
- **Kraft paper, Blush or Marigold:** mocked up and not picked.
- **Keep Oxblood and Plum too:** five colors to maintain for one theme.

## Consequences
- Light colors need the main action apart from the card color, so Swallowtail has new paints: `--main`, `--main-ink` and `--rib-ink`. A new light color sets only the paints. A dark one also needs the short block Deep teal has.
- Someone who had Playful Tactile saved and opened the app while Secret Note was the default has Secret Note saved now, because the app saves the theme it falls back to. They keep Secret Note until they pick another.
- An icon already saved to a home screen stays as it is until it's added again.

— Quark
