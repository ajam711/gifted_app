# Load only Gifted's own files

## Context
The privacy page says Gifted has no ads and no tracking. Dark, Forge & Seal and Christmas still loaded their fonts from Google, so Google saw a visit from anyone using them, and nothing would have stopped a tracker added by mistake later. On December 25 Z said yes to serving those fonts from Gifted and adding a rule that makes browsers refuse everything else.

## Decision
- **Fonts:** all ten families are files in `static/gifts/fonts/`, each with its OFL license.
- **The rule:** every page sends a Content-Security-Policy (`SECURE_CSP` in `settings.py`, sent by Django's own middleware) that allows Gifted's files only. Photos being added may also come from `data:` and `blob:`, which are the browser's own memory.
- **No scripts or styles inside a page:** the two small scripts that ran inside pages are now `boot.js` and `landing-boot.js`.
- **Google sign-in:** `form-action` names `accounts.google.com`, because some browsers apply it to the redirect after "Continue with Google". That lets people go to Google. It doesn't let Google's files into Gifted.
- `test_own_files_only.py` holds the exact rule and fails if it is dropped or loosened.

## Alternatives considered
- **A one-time code (nonce) on each script inside a page:** every page would differ each time it's sent, which breaks the tests that compare the list owner's page before and after a claim.
- **A fingerprint (hash) of each script in the rule:** adding a theme would mean editing `settings.py` every time.

## Consequences
- Anything new from another site (a script, a font, a picture, an embedded page) is refused until `SECURE_CSP` and the test change, and `settings.py` needs Z's approval.
- A new script or style needs its own file, and `style="..."` or `onclick="..."` in a template does nothing.
- HTMX's `hx-on` and other features that run text as code are switched off in `base.html`.
- Google's font files also covered Vietnamese, Cyrillic and Greek. Only Latin letters and their accents are kept here, as for the other themes, so other alphabets show in the device's own font.

— Quark
