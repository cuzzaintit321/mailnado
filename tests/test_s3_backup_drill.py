from contextlib import closing
import pathlib
import sqlite3
import tempfile
import unittest

from scripts.s3_backup_drill import put_verified, validate_target

KMS = "arn:aws:kms:us-east-1:123456789012:key/00000000-0000-0000-0000-000000000000"

class FakeS3:
    def __init__(self, versioning="Enabled", corrupt=False, encryption="aws:kms"):
        self.versioning = versioning
        self.corrupt = corrupt
        self.encryption = encryption
        self.uploads = {}
    def get_bucket_versioning(self, Bucket):
        return {"Status": self.versioning}
    def put_object(self, **kwargs):
        key = (kwargs["Bucket"], kwargs["Key"])
        self.uploads[key] = (kwargs["Body"].read(), kwargs)
        return {"VersionId": "version-test"}
    def head_object(self, Bucket, Key):
        _data, args = self.uploads[(Bucket, Key)]
        return {"VersionId": "version-test", "Metadata": args["Metadata"],
                "ServerSideEncryption": self.encryption,
                "SSEKMSKeyId": args["SSEKMSKeyId"]}
    def download_fileobj(self, bucket, key, fh, ExtraArgs):
        assert ExtraArgs == {"VersionId": "version-test"}
        data = self.uploads[(bucket, key)][0]
        fh.write(data + b"corrupt" if self.corrupt else data)

class BackupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.source = pathlib.Path(self.temp.name) / "workspace.db"
        with closing(sqlite3.connect(self.source)) as c:
            with c:
                c.execute("CREATE TABLE contacts (email TEXT)")
                c.execute("INSERT INTO contacts VALUES ('consented@example.test')")
    def tearDown(self):
        self.temp.cleanup()
    def invoke(self, client):
        return put_verified(self.source, "mailnado-backup-test", "workspace/a",
                            KMS, client=client, stamp="20261214T200000Z")
    def test_verified_backup_is_encrypted_versioned_and_restorable(self):
        initial = self.source.read_bytes()
        client = FakeS3()
        outcome = self.invoke(client)
        self.assertTrue(outcome["download_restore_verified"])
        self.assertTrue(outcome["encrypted_with_kms"])
        self.assertFalse(outcome["live_database_replaced"])
        self.assertEqual(self.source.read_bytes(), initial)
        self.assertEqual(len(client.uploads), 1)
        (body, headers) = next(iter(client.uploads.values()))
        self.assertGreater(len(body), 100)
        self.assertEqual(headers["ServerSideEncryption"], "aws:kms")
        self.assertEqual(headers["SSEKMSKeyId"], KMS)
    def test_missing_versioning_refused_before_upload(self):
        client = FakeS3(versioning="Suspended")
        with self.assertRaises(RuntimeError):
            self.invoke(client)
        self.assertEqual(client.uploads, {})
    def test_incorrect_encryption_or_corrupt_download_fail_closed(self):
        for s3 in (FakeS3(encryption="AES256"), FakeS3(corrupt=True)):
            with self.subTest(s3=s3):
                with self.assertRaises(RuntimeError):
                    self.invoke(s3)
    def test_invalid_destinations_and_symlinks_refused(self):
        for bucket, prefix, key in (
            ("invalid/host", "workspace", KMS),
            ("mailnado-backup-test", "../outside", KMS),
            ("mailnado-backup-test", "workspace/a", ""),
            ("mailnado-backup-test", "workspace//a", KMS)):
            with self.subTest(bucket=bucket, prefix=prefix):
                with self.assertRaises(ValueError):
                    validate_target(bucket, prefix, key, self.source)
        link = pathlib.Path(self.temp.name) / "linked.db"
        link.symlink_to(self.source)
        with self.assertRaises(ValueError):
            validate_target("mailnado-backup-test", "workspace", KMS, link)
