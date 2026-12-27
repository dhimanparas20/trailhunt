"""Nightly Postgres dump to S3, keeping the newest few.

A dump holds every account. It may share the media bucket, which can sit behind a
public CDN, so it stays outside the public folder and its name ends in a random
secret. Off until a bucket is configured.
"""

import logging
import os
import re
import secrets
import subprocess
import tempfile
from pathlib import Path

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger("core.backups")

# Only objects named like this are ever deleted.
NAME = re.compile(r"trailhunt-\d{8}T\d{6}Z(-[0-9a-f]{32})?\.dump$")


MAX_AGE_HOURS = 26


class BackupError(RuntimeError):
    pass


def configured() -> bool:
    return bool(settings.BACKUP_S3_BUCKET)


def _client():
    import boto3

    return boto3.client(
        "s3",
        region_name=settings.BACKUP_S3_REGION or None,
        aws_access_key_id=settings.BACKUP_AWS_ACCESS_KEY_ID or None,
        aws_secret_access_key=settings.BACKUP_AWS_SECRET_ACCESS_KEY or None,
    )


def _dump(target: Path) -> None:
    db = settings.DATABASES["default"]
    if "postgresql" not in db["ENGINE"]:
        raise BackupError("Backups need the Postgres database.")
    command = [
        "pg_dump", "--format=custom", "--no-owner", "--no-privileges",
        "--host", str(db["HOST"]), "--port", str(db["PORT"] or 5432),
        "--username", db["USER"], "--file", str(target), db["NAME"],
    ]  # fmt: skip
    env = {**os.environ, "PGPASSWORD": db["PASSWORD"]}
    result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=1800)  # noqa: S603
    if result.returncode != 0:
        raise BackupError(f"pg_dump failed: {result.stderr.strip()[-400:]}")
    if target.stat().st_size == 0:
        raise BackupError("pg_dump wrote an empty file.")


def _dumps(client, prefix: str) -> list[dict]:
    pages = client.get_paginator("list_objects_v2").paginate(Bucket=settings.BACKUP_S3_BUCKET, Prefix=prefix)
    return [
        item
        for page in pages
        for item in page.get("Contents", [])
        if NAME.fullmatch(item["Key"].removeprefix(prefix))
    ]


def _prune(client, prefix: str) -> list[str]:
    keys = sorted(item["Key"] for item in _dumps(client, prefix))
    old = keys[: -settings.BACKUP_KEEP]
    for key in old:
        client.delete_object(Bucket=settings.BACKUP_S3_BUCKET, Key=key)
    return old


def run_backup() -> dict:
    """Dump, upload, then prune. Older dumps are only removed after a new one is up."""
    if not configured():
        raise BackupError("BACKUP_S3_BUCKET is not set.")
    prefix = settings.BACKUP_S3_PREFIX.strip("/") + "/"
    public = getattr(settings, "AWS_LOCATION", "").strip("/")
    shared = settings.BACKUP_S3_BUCKET == getattr(settings, "AWS_STORAGE_BUCKET_NAME", "")
    if shared and (not public or prefix.startswith(public + "/")):
        raise BackupError("BACKUP_S3_PREFIX must be outside the folder that serves static and media files.")
    key = f"{prefix}trailhunt-{timezone.now():%Y%m%dT%H%M%SZ}-{secrets.token_hex(16)}.dump"
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "db.dump"
        _dump(path)
        size = path.stat().st_size
        client = _client()
        client.upload_file(str(path), settings.BACKUP_S3_BUCKET, key, ExtraArgs={"ServerSideEncryption": "AES256"})
    removed = _prune(client, prefix)
    # Never log or return the key: its random part is what hides the dump.
    logger.info("Database backup uploaded (%s bytes), removed %s old", size, len(removed))
    return {"bytes": size, "removed": len(removed)}


def check_age() -> float:
    """Hours since the newest dump. Raises when there is none from last night."""
    prefix = settings.BACKUP_S3_PREFIX.strip("/") + "/"
    newest = max((item["LastModified"] for item in _dumps(_client(), prefix)), default=None)
    if newest is None:
        raise BackupError("No database backup found.")
    hours = (timezone.now() - newest).total_seconds() / 3600
    if hours > MAX_AGE_HOURS:
        raise BackupError(f"The newest database backup is {hours:.0f} hours old.")
    return hours
