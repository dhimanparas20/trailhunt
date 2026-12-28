"""What an admin can clean up by hand, and how much each clean-up would free.

The nightly job (``core.maintenance``) already removes what is past its keeping
time; this goes further on request. Nothing here empties the store as a whole:
it may be shared with other apps and it holds waiting jobs.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

from django.apps import apps
from django.conf import settings
from django.contrib.sessions.models import Session
from django.core.files.storage import default_storage
from django.core.management import call_command
from django.db import connection
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken

from core import uptime
from core.redis_util import get_redis
from notifications.models import Notification
from treks.models import Trek

from . import health, storage
from .models import AdminLog, AdminSession, SiteEvent, StorageDay

logger = logging.getLogger(__name__)

WORD = "DELETE"
LOGGED_AS = "Clean-up: "
# A file is stored before the row that points to it is saved.
YOUNGEST = timedelta(days=1)
FILES_AT_ONCE = 300
SAVED = (uptime._GITHUB, health._BACKUP)


def _megabytes(size: int) -> str:
    return f"{size / 1024 / 1024:.1f} MB"


# -- files ----------------------------------------------------------------------


def unused_files() -> list[dict]:
    """Uploads no row points to, largest first. Refuses when the files and the
    database do not belong together, or it would call everything unused."""
    try:
        listing = list(storage.files())
    except Exception:  # noqa: BLE001 — bucket unreachable or listing not allowed
        logger.warning("Storage could not be listed", exc_info=True)
        raise ValidationError("The storage could not be listed. Nothing was deleted.") from None
    used, roots = storage.uploads()  # after the listing: a file attached meanwhile counts as used
    uploads = [row for row in listing if row[0].split("/")[0] in roots]
    if uploads and 2 * len(used & {row[0] for row in uploads}) <= len(used):
        raise ValidationError("Most files the database knows are not in this storage. Nothing was deleted.")
    before = timezone.now() - YOUNGEST
    rows = [
        {"name": name, "bytes": size, "at": changed}
        for name, size, changed in uploads
        if name not in used and changed < before
    ]
    return sorted(rows, key=lambda row: -row["bytes"])


def _delete_unused(days: int) -> str:
    rows = unused_files()
    done = size = 0
    for row in rows[:FILES_AT_ONCE]:
        try:
            default_storage.delete(row["name"])
        except Exception:  # noqa: BLE001
            logger.warning("An unused file could not be deleted", exc_info=True)
            continue
        done += 1
        size += row["bytes"]
    if rows and not done:
        raise ValidationError("The storage refused the delete. Its key may lack the delete permission.")
    storage.measure()
    left = len(rows) - done
    return f"{done} files deleted, {_megabytes(size)} freed." + (f" {left} left, run it again." if left else "")


def _without_thumbnail():
    return Trek.objects.exclude(Q(cover_image="") | Q(cover_image=None)).filter(
        Q(cover_thumbnail="") | Q(cover_thumbnail=None)
    )


def _make_thumbnails(days: int) -> str:
    from tasks.image_tasks import backfill_thumbnails_task

    _queue(backfill_thumbnails_task)
    return "Started. Up to 20 covers are done each time."


# -- database -------------------------------------------------------------------


def _older(rows, field: str, days: int):
    return rows.filter(**{f"{field}__lt": timezone.now() - timedelta(days=days)})


def _request_log():
    """The log's table, or None where logging is off (then it has no model)."""
    return apps.get_model("drf_api_logger", "APILogsModel") if settings.DRF_API_LOGGER_DATABASE else None


def _requests(days: int):
    log = _request_log()
    return _older(log.objects.all(), "added_on", days) if log else SiteEvent.objects.none()


def _visits(days: int):
    return _older(SiteEvent.objects.all(), "created_at", days)


def _notifications(days: int):
    return _older(Notification.objects.exclude(status=Notification.Status.PENDING), "created_at", days)


def _delete_rows(rows: Callable) -> Callable[[int], str]:
    def run(days: int) -> str:
        found = rows(days)
        count = found.count()
        found.delete()
        return f"{count} rows deleted."

    return run


def _expired() -> list:
    now = timezone.now()
    return [
        OutstandingToken.objects.filter(expires_at__lte=now),
        Session.objects.filter(expire_date__lt=now),
        _older(AdminSession.objects.all(), "created_at", 1),
    ]


def _delete_expired(days: int) -> str:
    count = sum(rows.count() for rows in _expired())
    call_command("flushexpiredtokens", verbosity=0)
    call_command("clearsessions", verbosity=0)
    _older(AdminSession.objects.all(), "created_at", 1).delete()
    return f"{count} expired sessions deleted."


def optimise() -> None:
    """Runs in the worker: it may take a while, but it locks nobody out."""
    with connection.cursor() as cursor:
        cursor.execute("VACUUM (ANALYZE)" if connection.vendor == "postgresql" else "VACUUM")


def _start_optimise(days: int) -> str:
    from tasks.maintenance_tasks import optimise_database_task

    _queue(optimise_database_task)
    return "Started. It takes from a few seconds to some minutes."


def _tables() -> dict:
    if connection.vendor != "postgresql":
        return {"dead": None, "bytes": None, "at": None}
    with connection.cursor() as cursor:
        cursor.execute("SELECT sum(n_dead_tup)::bigint, max(last_vacuum) FROM pg_stat_user_tables")
        dead, at = cursor.fetchone()
        cursor.execute("SELECT pg_database_size(current_database())")
        return {"dead": dead, "bytes": cursor.fetchone()[0], "at": at}


def _table_bytes(model) -> int | None:
    if model is None or connection.vendor != "postgresql":
        return None
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_total_relation_size(%s::regclass)", [model._meta.db_table])
        return cursor.fetchone()[0]


# -- store ----------------------------------------------------------------------


def _limit_keys() -> list[str]:
    redis = get_redis()
    return [key for match in ("throttle:*", "login:*") for key in redis.scan_iter(match=match, count=1000)]


def _delete_keys(keys: list[str]) -> int:
    redis = get_redis()
    return sum(redis.delete(*keys[at : at + 500]) for at in range(0, len(keys), 500))


def _reset_limits(days: int) -> str:
    return f"{_delete_keys(_limit_keys())} counters reset. Nobody is held back by a limit now."


def _forget_saved(days: int) -> str:
    _delete_keys(list(SAVED))
    return "Saved answers are gone. They are fetched again when needed."


def _purge_memory(days: int) -> str:
    redis = get_redis()
    before = int(redis.info().get("used_memory_rss", 0))
    redis.execute_command("MEMORY PURGE")
    freed = max(0, before - int(redis.info().get("used_memory_rss", 0)))
    return f"{_megabytes(freed)} given back to the server."


def _store() -> dict:
    try:
        redis = get_redis()
        info = redis.info()
        held = max(0, int(info.get("used_memory_rss", 0)) - int(info.get("used_memory", 0)))
        return {"ok": True, "limits": len(_limit_keys()), "saved": sum(map(redis.exists, SAVED)), "held": held}
    except Exception:  # noqa: BLE001
        return {"ok": False, "limits": None, "saved": None, "held": None}


# -- all of it --------------------------------------------------------------------


def _queue(task) -> None:
    try:
        task()
    except Exception:  # noqa: BLE001
        raise ValidationError("The job queue does not answer. Nothing was started.") from None


@dataclass(frozen=True)
class Task:
    name: str  # for the admin log
    run: Callable[[int], str]
    keep: tuple[int, ...] = ()  # the choices of "older than ... days"
    rows: Callable | None = None
    word: bool = False  # what it removes could still be wanted


TASKS = {
    "files": Task("unused uploads", _delete_unused, word=True),
    "thumbnails": Task("missing thumbnails", _make_thumbnails),
    "requests": Task("request log", _delete_rows(_requests), (7, 3, 1), _requests, word=True),
    "visits": Task("visits", _delete_rows(_visits), (90, 30, 7), _visits, word=True),
    "notifications": Task("notifications", _delete_rows(_notifications), (365, 180, 90), _notifications, word=True),
    "expired": Task("expired sessions", _delete_expired),
    "optimise": Task("optimise the database", _start_optimise),
    "limits": Task("rate limits", _reset_limits),
    "saved": Task("saved answers", _forget_saved),
    "memory": Task("store memory", _purge_memory),
}


def run(name: str, days: int) -> str:
    try:
        return TASKS[name].run(days)
    except ValidationError:
        raise
    except Exception:  # noqa: BLE001
        logger.warning("Clean-up failed: %s", name, exc_info=True)
        raise ValidationError("This clean-up failed. The server log says why.") from None


def answer() -> dict:
    day = StorageDay.objects.first()
    unused = (day.detail or {}).get("unused") if day else None
    done = AdminLog.objects.filter(action__startswith=LOGGED_AS).select_related("actor__profile")[:8]
    return {
        "older": {
            name: [{"days": days, "count": task.rows(days).count()} for days in task.keep]
            for name, task in TASKS.items()
            if task.rows
        },
        "bytes": {"requests": _table_bytes(_request_log()), "visits": _table_bytes(SiteEvent),
                  "notifications": _table_bytes(Notification)},
        "files": {**unused, "at": day.measured_at} if unused else None,
        "thumbnails": _without_thumbnail().count(),
        "expired": sum(rows.count() for rows in _expired()),
        "tables": _tables(),
        "store": _store(),
        "done": [
            {
                "id": row.pk,
                "at": row.created_at,
                "by": row.actor.display_name if row.actor else "Deleted account",
                "name": row.action.removeprefix(LOGGED_AS),
                "detail": row.detail,
            }
            for row in done
        ],
    }  # fmt: skip
