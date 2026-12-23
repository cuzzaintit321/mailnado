#!/usr/bin/env python3
"""Guarded operator-initiated S3 backup and off-host restore verification.

No public routes, automatic tasks, or implicit cloud mutations. Upload uses a
consistent SQLite snapshot with AWS KMS encryption and bucket versioning.
Verification downloads to a temporary isolated location, checks SHA-256 and
SQLite integrity, and NEVER replaces the live workspace DB.
"""
import argparse
from contextlib import closing
import hashlib
from pathlib import Path
import re
import sqlite3
import tempfile
from datetime import datetime, timezone

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backup import backup

BUCKET = re.compile(r"^(?!.*\.\.)(?!.*\.-)(?!.*-\.)(?![0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$)[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")
PREFIX = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9/_-]{0,127}$")

def validate_target(bucket, prefix, kms_key, source):
    if not isinstance(bucket, str) or not BUCKET.fullmatch(bucket) or bucket.startswith("xn--"):
        raise ValueError("Invalid S3 backup bucket")
    if not isinstance(prefix, str) or not PREFIX.fullmatch(prefix) or "//" in prefix or ".." in prefix:
        raise ValueError("Invalid S3 backup prefix")
    if not kms_key or not isinstance(kms_key, str) or not (
        kms_key.startswith("arn:aws:kms:") or kms_key.startswith("arn:aws-us-gov:kms:")
    ):
        raise ValueError("Explicit AWS KMS key ARN required")
    p = Path(source)
    if p.is_symlink() or not p.is_file():
        raise ValueError("Source database must be a non-symlink regular file")
    return p.resolve(strict=True)

def checksum(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()

def integrity(path):
    with closing(sqlite3.connect("file:" + str(Path(path).resolve()) + "?mode=ro", uri=True)) as c:
        if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("Backup SQLite integrity check failed")
        count = c.execute("""SELECT COUNT(*) FROM sqlite_master
                             WHERE type='table' AND name NOT LIKE 'sqlite_%'""").fetchone()[0]
        if count < 1:
            raise RuntimeError("Backup database has no application tables")

def enforce_bucket_versioning(client, bucket):
    status = client.get_bucket_versioning(Bucket=bucket).get("Status")
    if status != "Enabled":
        raise RuntimeError("S3 bucket versioning must be enabled before backing up")

def put_verified(source, bucket, prefix, kms_key, client=None, stamp=None):
    source = validate_target(bucket, prefix, kms_key, source)
    if client is None:
        import boto3
        client = boto3.client("s3")
    enforce_bucket_versioning(client, bucket)
    stamp = stamp or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    if not re.fullmatch(r"\d{8}T\d{6}Z", stamp):
        raise ValueError("Invalid timestamp")
    with tempfile.TemporaryDirectory(prefix="mailnado-cloud-backup-") as tmp:
        snapshot = Path(tmp) / "snapshot.sqlite3"
        restored = Path(tmp) / "download.sqlite3"
        backup(source, snapshot)
        integrity(snapshot)
        sha = checksum(snapshot)
        key = prefix.rstrip("/") + "/" + stamp + "-" + sha[:16] + ".sqlite3"
        with snapshot.open("rb") as fh:
            client.put_object(Bucket=bucket, Key=key, Body=fh,
                              ServerSideEncryption="aws:kms",
                              SSEKMSKeyId=kms_key,
                              Metadata={"sha256": sha, "application": "mailnado"})
        meta = client.head_object(Bucket=bucket, Key=key)
        if (meta.get("ServerSideEncryption") != "aws:kms"
                or meta.get("SSEKMSKeyId") != kms_key
                or meta.get("Metadata", {}).get("sha256") != sha
                or not meta.get("VersionId")):
            raise RuntimeError("Uploaded backup metadata or versioning verification failed")
        version = meta["VersionId"]
        # Read back exactly the new version, not the latest mutable bucket key.
        with restored.open("xb") as fh:
            client.download_fileobj(bucket, key, fh, ExtraArgs={"VersionId": version})
        if checksum(restored) != sha:
            raise RuntimeError("Off-host backup download checksum mismatch")
        integrity(restored)
        return {"bucket": bucket, "key": key, "version_id": version,
                "sha256": sha, "encrypted_with_kms": True,
                "download_restore_verified": True,
                "live_database_replaced": False}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, help="Existing MailNado SQLite database")
    parser.add_argument("--bucket", required=True, help="Versioned S3 bucket")
    parser.add_argument("--prefix", required=True, help="S3 key prefix")
    parser.add_argument("--kms-key", required=True, help="AWS KMS key ARN")
    parser.add_argument("--confirm-upload", action="store_true",
                        help="Explicit permission to create and read one encrypted S3 object")
    args = parser.parse_args()
    if not args.confirm_upload:
        parser.error("Refusing S3 mutation without --confirm-upload")
    result = put_verified(args.db, args.bucket, args.prefix, args.kms_key)
    print("Encrypted S3 backup and isolated read-back passed.")
    print("S3 object:", result["bucket"] + "/" + result["key"])
    print("Version:", result["version_id"])
    print("SHA-256:", result["sha256"])
    print("This does not prove restore time objectives or ongoing backup scheduling.")

if __name__ == "__main__":
    main()
