"""What the file storage holds: by folder, the largest files, unused ones.

Listing a bucket is slow, so it runs once a night (and on request) and the
answer is kept per day in ``StorageDay``.
"""

import logging
import os
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.core.files.storage import default_storage
from django.db.models import FileField
from django.utils import timezone

from core import backups

from .models import StorageDay

logger = logging.getLogger(__name__)

MOST_FILES = 200_000


def _bucket_files():
    """(path, bytes, changed) of everything under the app's folder of the bucket."""
    client = default_storage.connection.meta.client
    prefix = settings.AWS_LOCATION.strip("/") + "/"
    pages = client.get_paginator("list_objects_v2").paginate(Bucket=settings.AWS_STORAGE_BUCKET_NAME, Prefix=prefix)
    for page in pages:
        for item in page.get("Contents", []):
            yield item["Key"].removeprefix(prefix), item["Size"], item["LastModified"]


def _disk_files():
    root = Path(settings.MEDIA_ROOT)
    for folder, _, names in os.walk(root):
        for name in names:
            path = Path(folder) / name
            found = path.stat()
            yield path.relative_to(root).as_posix(), found.st_size, datetime.fromtimestamp(found.st_mtime, UTC)


def files():
    return _bucket_files() if settings.DJANGO_USE_S3 else _disk_files()


def uploads() -> tuple[set[str], set[str]]:
    """The uploads in use, and the top folders uploads are written to.

    In the bucket the app's own static files sit beside those folders.
    """
    used, roots = set(), set()
    for model in apps.get_models():
        for field in model._meta.concrete_fields:
            if isinstance(field, FileField):
                used.update(name for name in model._base_manager.values_list(field.name, flat=True) if name)
                roots.add(field.generate_filename(model(), "file.bin").split("/")[0])
    return used, roots | {name.split("/")[0] for name in used if "/" in name}


def measure() -> StorageDay:
    folders: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    kinds: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    unused = [0, 0]
    largest: list[tuple[int, str]] = []
    used, roots = uploads()
    count = total = 0
    for path, size, _ in files():
        count += 1
        total += size
        if count > MOST_FILES:
            break
        uploaded = path.split("/")[0] in roots
        folder = path.rpartition("/")[0] if uploaded else "App files (styles, scripts)"
        for bucket, key in ((folders, folder), (kinds, (path.rpartition(".")[2] or "none").lower()[:10])):
            bucket[key][0] += 1
            bucket[key][1] += size
        if uploaded:
            largest = sorted([*largest, (size, path)], reverse=True)[:10]
            if path not in used:
                unused[0] += 1
                unused[1] += size

    def rows(groups):
        ordered = sorted(groups.items(), key=lambda item: -item[1][1])
        return [{"name": name, "files": number, "bytes": size} for name, (number, size) in ordered]

    detail = {
        "folders": rows(folders),
        "kinds": rows(kinds)[:12],
        "largest": [{"name": name, "bytes": size} for size, name in largest],
        "unused": {"files": unused[0], "bytes": unused[1]},
        "backups": _backups(),
    }
    row, _ = StorageDay.objects.update_or_create(
        day=timezone.localdate(),
        defaults={"files": count, "bytes": total, "detail": detail, "measured_at": timezone.now()},
    )
    return row


def _backups() -> dict | None:
    if not backups.configured():
        return None
    try:
        dumps = backups._dumps(backups._client(), settings.BACKUP_S3_PREFIX.strip("/") + "/")
    except Exception:  # noqa: BLE001
        logger.warning("Backups could not be listed", exc_info=True)
        return None
    # Sizes and dates only: a dump's name is what hides it.
    newest = sorted(dumps, key=lambda item: item["LastModified"], reverse=True)
    return {
        "bytes": sum(item["Size"] for item in dumps),
        "files": [{"at": item["LastModified"].isoformat(), "bytes": item["Size"]} for item in newest],
    }


def answer() -> dict:
    days = list(StorageDay.objects.all()[:90])
    latest = days[0] if days else None
    return {
        "place": f"S3 bucket {settings.AWS_STORAGE_BUCKET_NAME}" if settings.DJANGO_USE_S3 else "Local disk",
        "cdn": bool(settings.DJANGO_USE_S3 and settings.AWS_S3_CUSTOM_DOMAIN),
        "measured_at": latest.measured_at if latest else None,
        "files": latest.files if latest else 0,
        "bytes": latest.bytes if latest else 0,
        "detail": latest.detail if latest else None,
        "history": [{"day": row.day, "files": row.files, "bytes": row.bytes} for row in reversed(days)],
    }
