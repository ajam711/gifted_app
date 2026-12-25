# Autofill from links, with photos kept in the database

**Context.** Issue #66: pasting a shop's link should fill in a gift's name, price and photo. That makes the server open addresses people type, and gives Gifted its first pictures to keep.

**Decision.**
- *Reading the page:* the server reads the page's own product data (JSON-LD, then Open Graph, then microdata) with the standard library. It opens public https addresses only, connects to the address it checked, checks every redirect, and stops after six seconds. It names itself, and a shop's refusal is final.
- *The photo:* Gifted keeps its own small copy instead of linking to the shop's. A link would break when the shop changes its page, and would tell the shop each time someone looks at the list. The browser shrinks the photo to 480 pixels, so no image library is needed, and the server only accepts a small JPEG.
- *Where it lives:* in SQLite, in its own table, `ItemPhoto`. The nightly copy then includes photos, a restore brings them back, and a photo is deleted with its gift.
- *Prices:* US dollars only, because the app shows every price in dollars. A price in another currency is named, not converted.

**Alternatives considered.**
- *Files on the volume:* the nightly copy doesn't cover them, and files and rows can drift apart.
- *Cloudflare R2:* another key and another place to delete from. Worth it if photos outgrow the database.
- *Pillow:* shrinks photos on the server, but it's a large dependency for one step the browser does already. It would be needed if photos ever arrive without a browser.
- *A paid product-data service, or posing as a normal browser:* would read more shops. The issue rules out paid services, and the second gets round shops that have said no.

**Consequences.**
- Some large shops refuse, Amazon and Walmart among them according to the issue. Those gifts are filled in by hand.
- A photo is usually 20 to 60 KB. Two hundred gifts with photos add roughly 8 MB to the database and to each nightly copy, which is small next to R2's free 10 GB.
- A lookup holds one of the two web workers for up to six seconds. That's fine for a few people. With open sign-ups (#27), give gunicorn threads first.
- Profile pictures (#28) and photo uploads (#29) can use the same shrinking and checking code.

Quark
