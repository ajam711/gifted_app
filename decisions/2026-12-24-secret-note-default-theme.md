# Make Secret Note the default theme and remove Playful Tactile

## Context
Gifted's earlier default (Playful Tactile) looked like a generic indie utility app rather than a private, thoughtful gift-exchange space. After comparing three light-canvas gift directions (Gift Tag & Stationery, Wrapped & Ribboned, and Secret Note / Keepsake) alongside Swallowtail Oxblood, Z chose **Secret Note** as the new default identity and asked to retire **Playful Tactile** from Settings.

## Decision
- Add **Secret Note** (`data-theme="keepsake"`) as the default theme for logged-out pages, new accounts, and users without a saved theme.
- Remove **Playful Tactile** (`tactile`) from Settings, CSS, JS, and icon sets (`icons/ribbon-blush/`). Existing sessions with `gifted-theme=tactile` saved in `localStorage` or cookies automatically fall back to `keepsake` via `normalizeTheme()` and `icon_key()`.
- Keep **Swallowtail** (Oxblood, Plum, Deep teal), **Dark**, **Retro**, **Postmark**, **Forge & Seal**, and **Christmas** as optional themes in Settings.
- Ship a dedicated **Secret Note** icon set (`icons/secret-note/`) depicting a folded warm-alabaster envelope sealed with a burgundy wax-seal `G`.

## Alternatives considered
- **Keeping Swallowtail Oxblood as default:** Bold and recognizable, but a lighter, calmer stationery canvas makes everyday list browsing and logged-out landing feel warmer and more intimate.
- **Keeping Playful Tactile as an optional theme:** Adds maintenance surface without serving a distinct gift-giving metaphor now that Secret Note, Swallowtail, Postmark, Forge & Seal, and Christmas cover the spectrum.

## Consequences
- Logged-out visitors and new users immediately see Secret Note's warm alabaster stone, double-hairline vellum cards, editorial serif display type, deep forest actions, and burgundy wax-seal claim mark, with zero external font requests on default load.
- Users who previously selected Playful Tactile smoothly transition to Secret Note without broken cookies or missing icons.
- Secret Note supports the existing Accent picker in Settings (defaulting to deep forest when no accent is chosen) while preserving its burgundy wax seal for claimed gifts.

— Graviton
