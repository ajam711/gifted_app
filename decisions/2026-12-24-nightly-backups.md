# Nightly backups to a bucket outside Railway

**Context.** Everyone's lists live in one SQLite file on one Railway volume. Railway's own volume backups need the Pro plan, and Gifted is on Hobby. Losing the volume, or a bad change to it, would lose everything.

**Decision.** `start.sh` checks once an hour, inside the web service, whether tonight's copy is due (after 08:00 UTC). `app/gifts/backup.py` copies the database with SQLite's online backup, checks the copy, compresses it and uploads it to a private Cloudflare R2 bucket, which Z chose. Every copy gets a new name, so a 30-day lock on the bucket never blocks an upload. The bucket deletes daily copies after 90 days and keeps one copy a month. It uses the standard library only, so there is no new dependency, and does nothing until the `BACKUP_S3_*` variables are set.

**Alternatives considered.**
- *A Railway cron service:* it can't reach the data, because a volume can't be shared between two services.
- *A scheduler that stays running (a thread or a second Django process):* with two gunicorn workers a thread would run twice, and a second process would use memory all month. An hourly check that exits costs almost nothing.
- *boto3:* a large dependency for one kind of request. The signing code is about 40 lines and is tested against the worked example in Amazon's documentation.
- *The app clearing old copies itself:* its key could then delete backups. The bucket's own rule does it instead, and the lock always wins over that rule.
- *A copy on the same volume, or in Railway's own buckets:* lost along with the volume or the account.
- *Backblaze B2:* also free at this size, and its key can be upload-only. R2's can't, so anyone with the app's key could read the copies. The lock still protects the last 30 days from being changed or deleted.

**Consequences.**
- Up to a day of changes can be lost, as long as the copies are running.
- A failed copy is retried every hour and leaves a `Backup problem` line in Railway's log. Nobody is told unless something reads that log.
- If copies stopped for 90 days, the daily ones would all be gone, but the monthly ones would stay.
- Whoever can open the bucket can read everything in the database, secret claims included.

Quark
