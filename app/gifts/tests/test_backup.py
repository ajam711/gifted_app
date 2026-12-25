"""The nightly backup, on made-up data and a pretend bucket on this machine.

Plain ``unittest`` with no Django, like the module it tests, so it also runs
with ``cd app && python -m unittest gifts.tests.test_backup``.
"""

import hashlib
import sqlite3
import tempfile
import threading
import unittest
from base64 import b64encode
from contextlib import closing, redirect_stderr, redirect_stdout
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import StringIO
from pathlib import Path
from unittest import mock

from gifts import backup

NIGHT = datetime(2026, 12, 24, 8, 20, tzinfo=UTC)
SECRET = "made-up-secret"
COPY = "daily/2026-12-24-082000.sqlite3.gz"
GIFTS = [("Red scarf", "Bea"), ("Board game", None)]


def make_database(path: Path, gifts: list[tuple[str, str | None]] = GIFTS) -> None:
    with closing(sqlite3.connect(path)) as database, database:
        database.executescript(
            """
            CREATE TABLE auth_user (id INTEGER PRIMARY KEY);
            CREATE TABLE django_migrations (id INTEGER PRIMARY KEY);
            CREATE TABLE gifts_person (id INTEGER PRIMARY KEY);
            CREATE TABLE gifts_item (
                id INTEGER PRIMARY KEY, title TEXT, claimed_by TEXT
            );
            """
        )
        database.executemany(
            "INSERT INTO gifts_item (title, claimed_by) VALUES (?, ?)", gifts
        )


def gifts_in(path: Path) -> list[tuple[str, str | None]]:
    with closing(sqlite3.connect(path)) as database:
        return database.execute(
            "SELECT title, claimed_by FROM gifts_item ORDER BY id"
        ).fetchall()


class FakeBucket(BaseHTTPRequestHandler):
    def do_PUT(self) -> None:
        body = self.rfile.read(int(self.headers["Content-Length"]))
        intact = (
            self.headers["Content-MD5"] == b64encode(hashlib.md5(body).digest()).decode()
            and self.headers["x-amz-content-sha256"] == hashlib.sha256(body).hexdigest()
        )
        status = self.server.answer if intact else 400
        if self.server.refuse and self.server.refuse in self.path:
            status = 403
        if self.path in self.server.files:
            status = 409  # locked: a copy can't be replaced
        if status == 200:
            self.server.files[self.path] = body
        self.send_response(status)
        self.end_headers()

    def log_message(self, *args: object) -> None:
        pass


class BackupTestCase(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.database = self.folder / "db.sqlite3"
        make_database(self.database)

        self.bucket = HTTPServer(("127.0.0.1", 0), FakeBucket)
        self.bucket.files = {}
        self.bucket.answer = 200
        self.bucket.refuse = None
        thread = threading.Thread(
            target=self.bucket.serve_forever, args=(0.01,), daemon=True
        )
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.bucket.server_close)
        self.addCleanup(self.bucket.shutdown)

        self.env = {
            "DJANGO_DB_PATH": str(self.database),
            "BACKUP_S3_ENDPOINT": f"http://127.0.0.1:{self.bucket.server_port}",
            "BACKUP_S3_BUCKET": "made-up-bucket",
            "BACKUP_S3_KEY_ID": "made-up-key-id",
            "BACKUP_S3_SECRET": SECRET,
        }

    def run_backup(self, now: datetime = NIGHT, only_if_due: bool = True) -> str | None:
        return backup.run(self.env, now, only_if_due=only_if_due)

    def download(self, name: str) -> Path:
        file = self.folder / Path(name).name
        file.write_bytes(self.bucket.files[f"/made-up-bucket/{name}"])
        return file


class RunTests(BackupTestCase):
    def test_copy_is_uploaded_and_opens(self) -> None:
        message = self.run_backup()

        self.assertIn(COPY, message)
        self.assertIn("integrity ok", message)
        file = self.download(COPY)
        self.assertIn("sound", backup.check(file))

    def test_first_copy_of_a_month_is_also_the_monthly_one(self) -> None:
        self.run_backup()
        self.run_backup(NIGHT + timedelta(days=1))
        self.assertEqual(
            sorted(self.bucket.files),
            [
                "/made-up-bucket/daily/2026-12-24-082000.sqlite3.gz",
                "/made-up-bucket/daily/2026-12-25-082000.sqlite3.gz",
                "/made-up-bucket/monthly/2026-12-24-082000.sqlite3.gz",
            ],
        )

    def test_works_with_a_lock_on_the_bucket(self) -> None:
        # The pretend bucket refuses to replace a file, as a locked one does.
        self.assertIsNotNone(self.run_backup())
        for minutes in range(1, 4):
            again = NIGHT + timedelta(minutes=minutes)
            self.assertIsNotNone(self.run_backup(again, only_if_due=False))
        (self.folder / backup.MARKER_NAME).unlink()
        self.assertIsNotNone(self.run_backup(NIGHT + timedelta(minutes=9)))

    def test_half_finished_run_can_be_repeated_on_a_locked_bucket(self) -> None:
        self.bucket.refuse = "/monthly/"
        with self.assertRaisesRegex(backup.BackupError, "403"):
            self.run_backup()
        self.bucket.refuse = None
        self.assertIsNotNone(self.run_backup(NIGHT + timedelta(hours=1)))

    def test_runs_once_a_night(self) -> None:
        self.assertIsNotNone(self.run_backup())
        self.assertIsNone(self.run_backup(NIGHT + timedelta(hours=1)))
        self.assertIsNone(self.run_backup(NIGHT + timedelta(hours=23)))
        self.assertIsNotNone(self.run_backup(NIGHT + timedelta(hours=24)))

    def test_failed_upload_is_tried_again_an_hour_later(self) -> None:
        self.bucket.answer = 403
        with self.assertRaisesRegex(backup.BackupError, "403"):
            self.run_backup()
        self.bucket.answer = 200
        self.assertIsNotNone(self.run_backup(NIGHT + timedelta(hours=1)))

    def test_unreachable_bucket_is_a_backup_error(self) -> None:
        self.env["BACKUP_S3_ENDPOINT"] = "http://127.0.0.1:9"
        with self.assertRaisesRegex(backup.BackupError, "Upload failed"):
            self.run_backup()

    def test_copy_taken_during_a_write_has_only_finished_changes(self) -> None:
        with closing(sqlite3.connect(self.database)) as writer:
            writer.execute("INSERT INTO gifts_item (title) VALUES ('Half-written')")
            self.run_backup()
            writer.rollback()
        file = self.download(COPY)
        self.assertIn("sound", backup.check(file))
        fresh = {"DJANGO_DB_PATH": str(self.folder / "fresh.sqlite3")}
        backup.restore(fresh, file, NIGHT)
        self.assertEqual(gifts_in(self.folder / "fresh.sqlite3"), GIFTS)

    def test_missing_database_is_not_backed_up_as_an_empty_one(self) -> None:
        self.env["DJANGO_DB_PATH"] = str(self.folder / "nowhere.sqlite3")
        with self.assertRaises(backup.BackupError):
            self.run_backup()
        self.assertEqual(self.bucket.files, {})
        self.assertFalse((self.folder / "nowhere.sqlite3").exists())

    def test_database_without_gifted_tables_never_replaces_a_copy(self) -> None:
        empty = self.folder / "empty.sqlite3"
        with closing(sqlite3.connect(empty)) as database, database:
            database.execute("CREATE TABLE other (id INTEGER)")
        self.env["DJANGO_DB_PATH"] = str(empty)
        with self.assertRaisesRegex(backup.BackupError, "tables are missing"):
            self.run_backup()
        self.assertEqual(self.bucket.files, {})


class RestoreTests(BackupTestCase):
    def test_restore_brings_back_lists_and_claims(self) -> None:
        self.run_backup()
        file = self.download(COPY)
        with closing(sqlite3.connect(self.database)) as database, database:
            database.execute("DELETE FROM gifts_item")
            database.execute("INSERT INTO gifts_item (title) VALUES ('After')")

        message = backup.restore(self.env, file, NIGHT)

        self.assertEqual(gifts_in(self.database), GIFTS)
        kept = self.folder / "before-restore-20261224T082000Z.sqlite3"
        self.assertIn(kept.name, message)
        self.assertEqual(gifts_in(kept), [("After", None)])

    def test_restore_over_a_damaged_database(self) -> None:
        self.run_backup()
        file = self.download(COPY)
        self.database.write_bytes(b"not a database" * 500)

        backup.restore(self.env, file, NIGHT)

        self.assertEqual(gifts_in(self.database), GIFTS)
        kept = self.folder / "before-restore-20261224T082000Z.sqlite3"
        self.assertTrue(kept.read_bytes().startswith(b"not a database"))

    def test_restore_onto_a_new_server(self) -> None:
        self.run_backup()
        file = self.download(COPY)
        new = self.folder / "new.sqlite3"
        backup.restore({"DJANGO_DB_PATH": str(new)}, file, NIGHT)
        self.assertEqual(gifts_in(new), GIFTS)

    def test_damaged_copy_is_refused_and_live_data_is_untouched(self) -> None:
        self.run_backup()
        file = self.download(COPY)
        file.write_bytes(file.read_bytes()[:200])
        with self.assertRaises(backup.BackupError):
            backup.restore(self.env, file, NIGHT)
        self.assertEqual(gifts_in(self.database), GIFTS)


class PrivacyTests(BackupTestCase):
    def main(self, *args: str) -> tuple[int, str]:
        output = StringIO()
        with (
            mock.patch.dict("os.environ", self.env),
            redirect_stdout(output),
            redirect_stderr(output),
        ):
            code = backup.main(list(args))
        return code, output.getvalue()

    def test_log_lines_hold_no_keys_and_no_data(self) -> None:
        good = self.main("run")
        self.bucket.answer = 403
        bad = self.main("run")
        self.assertEqual((good[0], bad[0]), (0, 1))
        self.assertIn("Backup saved", good[1])
        self.assertIn("Backup problem", bad[1])
        for text in (good[1], bad[1]):
            for private in (SECRET, "made-up-key-id", "scarf", "Bea"):
                self.assertNotIn(private, text)

    def test_any_s3_compatible_service_by_settings_alone(self) -> None:
        for endpoint, region, host, signed_for in (
            (
                "s3.us-east-005.backblazeb2.com",
                "us-east-005",
                "made-up-bucket.s3.us-east-005.backblazeb2.com",
                "us-east-005",
            ),
            (
                "https://abc123.r2.cloudflarestorage.com/made-up-bucket",
                "",
                "made-up-bucket.abc123.r2.cloudflarestorage.com",
                "auto",
            ),
            (
                "https://t3.storageapi.dev",
                "",
                "made-up-bucket.t3.storageapi.dev",
                "auto",
            ),
        ):
            with (
                self.subTest(endpoint),
                mock.patch("http.client.HTTPSConnection") as connection,
            ):
                connection.return_value.getresponse.return_value.status = 200
                self.env["BACKUP_S3_ENDPOINT"] = endpoint
                self.env["BACKUP_S3_REGION"] = region
                self.run_backup(only_if_due=False)

                self.assertEqual(connection.call_args.args, (host,))
                method, path = connection.return_value.request.call_args_list[0].args
                headers = connection.return_value.request.call_args.kwargs["headers"]
                self.assertEqual((method, path), ("PUT", f"/{COPY}"))
                self.assertIn(f"/20261224/{signed_for}/s3/", headers["authorization"])

    def test_only_https_buckets(self) -> None:
        self.env["BACKUP_S3_ENDPOINT"] = "http://bucket.example.com"
        with self.assertRaisesRegex(backup.BackupError, "https"):
            self.run_backup()

    def test_missing_variable_is_named(self) -> None:
        del self.env["BACKUP_S3_SECRET"]
        with self.assertRaisesRegex(backup.BackupError, "BACKUP_S3_SECRET is not set"):
            self.run_backup()


class SigningTests(unittest.TestCase):
    def test_matches_the_worked_example_in_the_s3_documentation(self) -> None:
        body = b"Welcome to Amazon S3."
        headers = backup.sign_put(
            host="examplebucket.s3.amazonaws.com",
            path="/test%24file.text",
            headers={
                "Date": "Fri, 24 May 2013 00:00:00 GMT",
                "x-amz-storage-class": "REDUCED_REDUNDANCY",
            },
            payload_hash=hashlib.sha256(body).hexdigest(),
            key_id="AKIAIOSFODNN7EXAMPLE",
            secret="wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
            region="us-east-1",
            now=datetime(2013, 5, 24, tzinfo=UTC),
        )
        self.assertTrue(
            headers["authorization"].endswith(
                "Signature="
                "98ad721746da40c64f1a55b78f14c238d841ea1380cd77a1b5971af0ece108bd"
            ),
            headers["authorization"],
        )
