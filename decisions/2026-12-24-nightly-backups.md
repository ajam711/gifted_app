# Nightly backups to a bucket outside the volume

**Context.** Everyone's lists live in one SQLite file on one Railway volume. Railway's own volume backups need the Pro plan, and Gifted is on Hobby. Losing the volume, or a bad change to it, would lose everything.

**Decision.** `start.sh` checks once an hour, inside the web service, whether tonight's copy is due (after 08:00 UTC). `app/gifts/backup.py` copies the database with SQLite's online backup, checks the copy, compresses it and uploads it to a private S3-compatible bucket. Copies rotate through 43 fixed names: one per day of the month and one per month. It uses the standard library only, so there is no new dependency. It does nothing until the `BACKUP_S3_*` variables are set.

**Alternatives considered.**
- *A Railway cron service:* it can't reach the data, because a volume can't be shared between two services.
- *A scheduler that stays running (a thread or a second Django process):* with two gunicorn workers a thread would run twice, and a second process would use memory all month. An hourly check that exits costs almost nothing.
- *boto3:* a large dependency for one kind of request. The signing code is about 40 lines and is tested against the worked example in Amazon's documentation.
- *A copy on the same volume:* lost along with the volume, so not a backup.
- *Where the bucket lives:* the code works with any S3-compatible one. Railway's own buckets cost about 2 cents a month but sit in the same account as the app. Backblaze B2 (first 10 GB free) is outside it. Cloudflare R2 is also free at this size but has to be added to a Cloudflare account as a purchase first.

**Consequences.**
- Up to a day of changes can be lost, never more than that if the copies are running.
- A failed copy is retried every hour and leaves a `Backup problem` line in Railway's log. Nobody is told unless something reads that log.
- With a write-only key (Backblaze offers one, Cloudflare and Railway don't), someone who got into the app could not read or list old copies.
- Whoever can open the bucket can read everything in the database, secret claims included.

Quark
