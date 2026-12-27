from datetime import timedelta
from unittest import mock

from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from core import backups
from tasks.backup_tasks import nightly_backup_task


class FakeS3:
    def __init__(self, keys=(), fail_upload=False):
        self.keys = list(keys)
        self.fail_upload = fail_upload
        self.extra = None
        self.age = timedelta(0)

    def upload_file(self, path, bucket, key, ExtraArgs):
        if self.fail_upload:
            raise OSError("network down")
        self.keys.append(key)
        self.extra = ExtraArgs

    def get_paginator(self, name):
        def pages(Bucket, Prefix):
            return [{"Contents": [{"Key": k, "LastModified": timezone.now() - self.age} for k in self.keys if k.startswith(Prefix)]}]

        return mock.Mock(paginate=pages)

    def delete_object(self, Bucket, Key):
        self.keys.remove(Key)


def dumps(count):
    return [f"backups/trailhunt/trailhunt-202601{day:02d}T000000Z.dump" for day in range(1, count + 1)]


@override_settings(
    BACKUP_S3_BUCKET="private-backups",
    BACKUP_S3_PREFIX="backups/trailhunt",
    BACKUP_KEEP=5,
    AWS_STORAGE_BUCKET_NAME="media",
    AWS_LOCATION="trailhunt",
)
class BackupTests(SimpleTestCase):
    def run_with(self, client):
        def dump(path):
            path.write_bytes(b"dump")

        with mock.patch.object(backups, "_client", return_value=client), mock.patch.object(backups, "_dump", dump):
            before = set(client.keys)
            result = backups.run_backup()
            return {**result, "new": next(iter(set(client.keys) - before), None)}

    def test_keeps_the_newest_five_and_uploads_encrypted(self):
        client = FakeS3(dumps(7))
        result = self.run_with(client)
        self.assertEqual(len(client.keys), 5)
        self.assertIsNotNone(result["new"])
        self.assertNotIn("key", result)  # results and logs never name the dump
        self.assertEqual(sorted(client.keys)[:4], dumps(7)[-4:])
        self.assertEqual(client.extra, {"ServerSideEncryption": "AES256"})

    def test_never_deletes_other_files(self):
        others = ["backups/trailhunt/notes.txt", "backups/trailhunt/manual/trailhunt-20200101T000000Z.dump"]
        client = FakeS3(others + dumps(9))
        self.run_with(client)
        self.assertTrue(set(others) <= set(client.keys))

    def test_failed_upload_deletes_nothing(self):
        client = FakeS3(dumps(7), fail_upload=True)
        with self.assertRaises(OSError):
            self.run_with(client)
        self.assertEqual(client.keys, dumps(7))

    def test_shares_the_media_bucket_only_outside_the_public_folder(self):
        with override_settings(AWS_STORAGE_BUCKET_NAME="private-backups"):
            client = FakeS3()
            key = self.run_with(client)["new"]
            self.assertRegex(key, r"^backups/trailhunt/trailhunt-\d{8}T\d{6}Z-[0-9a-f]{32}\.dump$")
            for prefix in ("trailhunt/backups", "trailhunt"):
                with override_settings(BACKUP_S3_PREFIX=prefix):
                    with self.assertRaisesMessage(backups.BackupError, "outside the folder"):
                        backups.run_backup()

    def test_names_never_repeat(self):
        client = FakeS3()
        self.assertNotEqual(self.run_with(client)["new"], self.run_with(client)["new"])

    def test_an_old_or_missing_backup_raises(self):
        client = FakeS3(dumps(2))
        with mock.patch.object(backups, "_client", return_value=client):
            with self.assertRaisesMessage(backups.BackupError, "hours old"):
                client.age = timedelta(hours=30)
                backups.check_age()
            client.age = timedelta(hours=5)
            self.assertAlmostEqual(backups.check_age(), 5, places=1)
            client.keys = []
            with self.assertRaisesMessage(backups.BackupError, "No database backup"):
                backups.check_age()

    def test_does_nothing_until_configured(self):
        with override_settings(BACKUP_S3_BUCKET=""), mock.patch.object(backups, "run_backup") as run:
            self.assertIsNone(nightly_backup_task.call_local())
        run.assert_not_called()
