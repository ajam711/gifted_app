"""Nightly copy of the database, kept outside the Railway volume.

``start.sh`` runs ``python -m gifts.backup run --if-due`` once an hour. The
first run after 08:00 UTC makes a copy with SQLite's online backup, checks it,
compresses it and uploads it to a private S3-compatible bucket. A run that
fails is tried again an hour later.

Every copy gets a new name, under ``daily/`` and, for the first of each month,
``monthly/`` too. The app never replaces or deletes one, so the bucket can lock
them. The bucket's own rule clears old daily copies.

Standard library only: a copy can be checked on any computer with Python, and
the hourly check stays cheap because it never loads Django.

The database is private. Nothing here prints what is in it, and errors name
the problem without the keys.
"""

import argparse
import gzip
import hashlib
import hmac
import http.client
import os
import shutil
import sqlite3
import sys
import tempfile
from base64 import b64encode
from collections.abc import Mapping
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import quote, urlsplit

DUE_HOUR_UTC = 8  # 2 or 3 AM in Austin
MARKER_NAME = "last-backup.txt"
REQUIRED_TABLES = {"auth_user", "django_migrations", "gifts_item", "gifts_person"}
LOCAL_HOSTS = {"localhost", "127.0.0.1"}


class BackupError(Exception):
    """A backup or restore stopped. The message is safe to log."""


# --- Copy and check -------------------------------------------------------


def _open_existing(path: Path) -> sqlite3.Connection:
    # mode=rw fails on a missing file; a plain connect would create an empty one.
    try:
        return sqlite3.connect(f"{path.resolve().as_uri()}?mode=rw", uri=True, timeout=30)
    except sqlite3.Error as error:
        raise BackupError(f"Could not open the database: {error}") from None


def copy_database(source: Path, target: Path) -> None:
    """Copy a database that may be in use, as SQLite's online backup."""

    with (
        closing(_open_existing(source)) as live,
        closing(sqlite3.connect(target, timeout=30)) as copy,
    ):
        try:
            live.backup(copy)
        except sqlite3.Error as error:
            raise BackupError(f"Could not copy the database: {error}") from None


def check_database(path: Path) -> None:
    """Raise unless the file is a sound copy of a Gifted database."""

    with closing(_open_existing(path)) as copy:
        try:
            problems = copy.execute("PRAGMA integrity_check").fetchall()
            tables = {
                name
                for (name,) in copy.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
        except sqlite3.Error as error:
            raise BackupError(f"The copy can't be read: {error}") from None
    if problems != [("ok",)]:
        raise BackupError("The copy failed SQLite's integrity check.")
    if not REQUIRED_TABLES <= tables:
        raise BackupError("The copy isn't a Gifted database: tables are missing.")


def make_copy(source: Path, folder: Path) -> Path:
    """A checked, compressed copy of ``source`` inside ``folder``."""

    plain = folder / "copy.sqlite3"
    packed = folder / "copy.sqlite3.gz"
    copy_database(source, plain)
    check_database(plain)
    with plain.open("rb") as raw, gzip.open(packed, "wb") as out:
        shutil.copyfileobj(raw, out)
    return packed


# --- When a copy is due ---------------------------------------------------


def read_marker(marker: Path) -> datetime | None:
    """When the last upload finished, or None if unknown."""

    try:
        when = datetime.fromisoformat(marker.read_text().strip())
    except (OSError, ValueError):
        return None
    return when if when.tzinfo else None


def is_due(last: datetime | None, now: datetime) -> bool:
    due = now.replace(hour=DUE_HOUR_UTC, minute=0, second=0, microsecond=0)
    if due > now:
        due -= timedelta(days=1)
    # A marker from the future is a wrong clock, not a finished copy.
    return last is None or last < due or last > now


def copy_names(last: datetime | None, now: datetime) -> list[str]:
    """Where this copy goes. A month's first copy is also kept as a monthly one."""

    file = f"{now:%Y-%m-%d-%H%M%S}.sqlite3.gz"
    if last is None or (last.year, last.month) != (now.year, now.month):
        return [f"daily/{file}", f"monthly/{file}"]
    return [f"daily/{file}"]


# --- Upload ---------------------------------------------------------------


def sign_put(
    *,
    host: str,
    path: str,
    headers: Mapping[str, str],
    payload_hash: str,
    key_id: str,
    secret: str,
    region: str,
    now: datetime,
) -> dict[str, str]:
    """Headers for a PUT signed with AWS Signature Version 4."""

    stamp = f"{now:%Y%m%dT%H%M%SZ}"
    scope = f"{now:%Y%m%d}/{region}/s3/aws4_request"
    signed = {
        **{name.lower(): value for name, value in headers.items()},
        "host": host,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": stamp,
    }
    names = ";".join(sorted(signed))
    canonical = "\n".join(
        [
            "PUT",
            path,
            "",
            *(f"{name}:{signed[name]}" for name in sorted(signed)),
            "",
            names,
            payload_hash,
        ]
    )
    to_sign = "\n".join(
        ["AWS4-HMAC-SHA256", stamp, scope, hashlib.sha256(canonical.encode()).hexdigest()]
    )
    key = f"AWS4{secret}".encode()
    for part in (*scope.split("/"), to_sign):
        key = hmac.digest(key, part.encode(), "sha256")
    signed["authorization"] = (
        f"AWS4-HMAC-SHA256 Credential={key_id}/{scope}, "
        f"SignedHeaders={names}, Signature={key.hex()}"
    )
    return signed


class Bucket:
    """A private S3-compatible bucket this app can add files to."""

    def __init__(self, env: Mapping[str, str]) -> None:
        def need(name: str) -> str:
            value = env.get(name, "").strip()
            if not value:
                raise BackupError(f"{name} is not set.")
            return value

        self.name = need("BACKUP_S3_BUCKET")
        self.key_id = need("BACKUP_S3_KEY_ID")
        self.secret = need("BACKUP_S3_SECRET")
        self.region = env.get("BACKUP_S3_REGION", "").strip() or "auto"
        endpoint = need("BACKUP_S3_ENDPOINT")
        parts = urlsplit(endpoint if "://" in endpoint else f"https://{endpoint}")
        self.local = parts.hostname in LOCAL_HOSTS
        if not parts.hostname or (parts.scheme != "https" and not self.local):
            raise BackupError("BACKUP_S3_ENDPOINT must be an https address.")
        self.endpoint_host = parts.netloc

    def put(self, name: str, packed: Path, now: datetime) -> None:
        body = packed.read_bytes()
        # The bucket's name goes in front of the host. A test server on this
        # machine has no such host, so there it goes in the path.
        if self.local:
            host, path = self.endpoint_host, f"/{self.name}/{name}"
            connection = http.client.HTTPConnection(host, timeout=60)
        else:
            host, path = f"{self.name}.{self.endpoint_host}", f"/{name}"
            connection = http.client.HTTPSConnection(host, timeout=60)
        path = quote(path)
        headers = sign_put(
            host=host,
            path=path,
            # The bucket refuses the upload if what arrives doesn't match this.
            headers={
                "Content-MD5": b64encode(hashlib.md5(body).digest()).decode(),
                "Content-Type": "application/gzip",
            },
            payload_hash=hashlib.sha256(body).hexdigest(),
            key_id=self.key_id,
            secret=self.secret,
            region=self.region,
            now=now,
        )
        try:
            with closing(connection):
                connection.request("PUT", path, body=body, headers=headers)
                status = connection.getresponse().status
        except (OSError, http.client.HTTPException) as error:
            raise BackupError(f"Upload failed: {type(error).__name__}.") from None
        if status != 200:
            # The response body can repeat the key's id, so only the number is kept.
            raise BackupError(f"Upload refused with status {status}.")


# --- Commands -------------------------------------------------------------


def database_path(env: Mapping[str, str]) -> Path:
    return Path(
        env.get("DJANGO_DB_PATH") or Path(__file__).resolve().parent.parent / "db.sqlite3"
    )


def run(env: Mapping[str, str], now: datetime, *, only_if_due: bool) -> str | None:
    """Make and upload a copy. Returns a line for the log, or None if not due."""

    database = database_path(env)
    marker = database.with_name(MARKER_NAME)
    last = read_marker(marker)
    if only_if_due and not is_due(last, now):
        return None
    bucket = Bucket(env)
    with tempfile.TemporaryDirectory() as folder:
        packed = make_copy(database, Path(folder))
        names = copy_names(last, now)
        for name in names:
            bucket.put(name, packed, now)
        size = packed.stat().st_size
    marker.write_text(now.isoformat())
    return f"Backup saved: {' and '.join(names)}, {size / 1024:.0f} KB, integrity ok."


def _unpack(file: Path, folder: Path) -> Path:
    if file.suffix != ".gz":
        return file
    plain = folder / "restore.sqlite3"
    try:
        with gzip.open(file, "rb") as packed, plain.open("wb") as out:
            shutil.copyfileobj(packed, out)
    except (OSError, EOFError) as error:
        raise BackupError(f"Could not unpack the copy: {error}") from None
    return plain


def check(file: Path) -> str:
    with tempfile.TemporaryDirectory() as folder:
        check_database(_unpack(file, Path(folder)))
    return "This copy is sound and can be restored."


def restore(env: Mapping[str, str], file: Path, now: datetime) -> str:
    """Put a copy back as the live database, keeping what was there."""

    database = database_path(env)
    with tempfile.TemporaryDirectory() as folder:
        plain = _unpack(file, Path(folder))
        check_database(plain)
        kept = None
        if database.exists():
            kept = database.with_name(f"before-restore-{now:%Y%m%dT%H%M%SZ}.sqlite3")
            try:
                copy_database(database, kept)
            except BackupError:
                # Too damaged for SQLite to read. Keep the file itself, and
                # clear the way for a new one.
                kept.unlink(missing_ok=True)
                database.replace(kept)
                for leftover in ("-journal", "-wal", "-shm"):
                    database.with_name(database.name + leftover).unlink(missing_ok=True)
        copy_database(plain, database)
    check_database(database)
    ending = f" The data it replaced is in {kept.name}." if kept else ""
    return f"Restored.{ending} Redeploy now, so migrations run."


def main(args: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m gifts.backup")
    commands = parser.add_subparsers(dest="command", required=True)
    run_parser = commands.add_parser("run", help="Make a copy and upload it.")
    run_parser.add_argument(
        "--if-due", action="store_true", help="Skip if tonight's copy is already made."
    )
    for name, text in (
        ("check", "Check that a copy can be restored."),
        ("restore", "Replace the live database with a copy."),
    ):
        commands.add_parser(name, help=text).add_argument("file", type=Path)
    options = parser.parse_args(args)

    now = datetime.now(UTC)
    try:
        if options.command == "run":
            message = run(os.environ, now, only_if_due=options.if_due)
        elif options.command == "check":
            message = check(options.file)
        else:
            message = restore(os.environ, options.file, now)
    except BackupError as error:
        print(f"Backup problem ({options.command}): {error}", file=sys.stderr, flush=True)
        return 1
    if message:
        print(message, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
