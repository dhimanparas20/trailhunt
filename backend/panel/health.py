"""How the app is doing: database, store, worker, backups, requests, errors."""

import json
import logging
import os
import platform
import shutil
import time
from datetime import timedelta

import django
import requests
from django.conf import settings
from django.db import connection
from django.utils import timezone

from core import backups, mail, uptime
from core.redis_util import get_redis
from core.version import __version__, built_at
from notifications.services import vapid_keys

from .middleware import STEPS_MS, day_key, routes_key

logger = logging.getLogger(__name__)

ERRORS = "panel:errors"
_BACKUP, _BACKUP_FRESH_S = "panel:backup", 600
_REQUEST_DAYS = 14


def _database() -> dict:
    started = time.monotonic()
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        took = round((time.monotonic() - started) * 1000, 1)
        if connection.vendor != "postgresql":
            return {"ok": True, "ms": took}
        cursor.execute(
            "SELECT pg_database_size(current_database()),"
            " (SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()),"
            " current_setting('max_connections')::int, current_setting('server_version'),"
            " (SELECT round(100.0 * blks_hit / nullif(blks_hit + blks_read, 0), 1)::float"
            "  FROM pg_stat_database WHERE datname = current_database()),"
            " (SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
            "  AND state = 'active' AND now() - query_start > interval '5 seconds')"
        )
        size, used, most, version, hits, slow = cursor.fetchone()
        cursor.execute(
            "SELECT relname, pg_total_relation_size(relid), n_live_tup FROM pg_stat_user_tables"
            " ORDER BY 2 DESC LIMIT 12"
        )
        tables = [{"name": name, "bytes": size_, "rows": rows} for name, size_, rows in cursor.fetchall()]
    return {
        "ok": True,
        "ms": took,
        "bytes": size,
        "connections": used,
        "max_connections": most,
        "version": version,
        "cache_hit_percent": hits,
        "slow_queries": slow,
        "tables": tables,
    }


def _store() -> dict:
    try:
        started = time.monotonic()
        info = get_redis().info()
        took = round((time.monotonic() - started) * 1000, 1)
    except Exception:  # noqa: BLE001
        return {"ok": False, "warnings": ["The store does not answer: limits are off and no job runs."]}
    used, most = int(info.get("used_memory", 0)), int(info.get("maxmemory", 0))
    policy = info.get("maxmemory_policy", "")
    warnings = []
    if most and used / most > 0.8:
        warnings.append("The store is more than 80% full.")
    if most and policy not in ("noeviction", ""):
        warnings.append(f"When the store is full it drops keys ({policy}), waiting jobs included.")
    if not int(info.get("aof_enabled", 0)) and not int(info.get("rdb_last_save_time", 0)):
        warnings.append("Nothing in the store survives a restart.")
    return {
        "ok": True,
        "ms": took,
        "version": info.get("valkey_version") or info.get("redis_version", ""),
        "bytes": used,
        "max_bytes": most,
        "policy": policy,
        "warnings": warnings,
        "hits": int(info.get("keyspace_hits", 0)),
        "misses": int(info.get("keyspace_misses", 0)),
        "evicted": int(info.get("evicted_keys", 0)),
        "expired": int(info.get("expired_keys", 0)),
        "clients": int(info.get("connected_clients", 0)),
        "per_second": int(info.get("instantaneous_ops_per_sec", 0)),
        "up_seconds": int(info.get("uptime_in_seconds", 0)),
        "keys": _key_groups(),
    }


# First words of this app's keys. The store may be shared with other apps, whose
# keys are only counted together.
_GROUPS = {
    "throttle": "Rate limits", "login": "Sign-in limits", "auth": "Ended sessions", "otp": "One-time codes",
    "uptime": "Status page", "panel": "Admin panel", "alert": "Error mails", "trailhunt": "Popular trips and queue",
    "huey": "Job queue",
}  # fmt: skip
_MOST_KEYS = 20_000


def _key_groups() -> dict:
    counts: dict[str, int] = {}
    seen = 0
    for key in get_redis().scan_iter(count=1000):
        seen += 1
        name = _GROUPS.get(str(key).replace(".", ":").split(":")[0], "Other")
        counts[name] = counts.get(name, 0) + 1
        if seen >= _MOST_KEYS:
            break
    rows = [{"name": name, "count": count} for name, count in sorted(counts.items(), key=lambda item: -item[1])]
    return {"groups": rows, "complete": seen < _MOST_KEYS}


def _app() -> dict:
    disk = shutil.disk_usage("/")
    try:
        load = os.getloadavg()[0]
    except (AttributeError, OSError):  # not on Windows
        load = None
    return {
        "django": django.get_version(),
        "python": platform.python_version(),
        "load": round(load, 2) if load is not None else None,
        "cpus": os.cpu_count(),
        "disk_used": disk.used,
        "disk_total": disk.total,
        "memory": _memory(),
    }


def _memory() -> dict | None:
    """The server's memory, from the kernel (Linux only)."""
    try:
        with open("/proc/meminfo") as lines:
            values = {name: int(rest.split()[0]) * 1024 for name, _, rest in (line.partition(":") for line in lines)}
        return {"used": values["MemTotal"] - values["MemAvailable"], "total": values["MemTotal"]}
    except (OSError, KeyError, ValueError):
        return None


# -- timings, one sample every five minutes ------------------------------------

_SAMPLES, _KEEP_SAMPLES = "panel:samples", 288  # a day


def _timed(call) -> int | None:
    started = time.monotonic()
    try:
        call()
    except Exception:  # noqa: BLE001 — a part that does not answer has no time
        return None
    return round((time.monotonic() - started) * 1000)


def _get(url: str) -> None:
    with requests.get(url, timeout=5, stream=True, headers={"User-Agent": "trailhunt-check"}) as response:
        response.raise_for_status()


def _query() -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")


def _storage_file() -> None:
    from treks.models import Trek

    name = Trek.objects.exclude(cover_image="").order_by("-pk").values_list("cover_image", flat=True).first()
    if not name:
        raise LookupError("no file to ask for")
    uptime._ask_media(name)


def sample() -> dict:
    """How long each part takes to answer, as seen from the server."""
    return {
        "t": timezone.now().isoformat(),
        "database": _timed(_query),
        "store": _timed(lambda: get_redis().ping()),
        "website": _timed(lambda: _get(settings.FRONTEND_URL)),
        "storage": _timed(_storage_file),
    }


def keep_sample() -> None:
    """Called by the worker's five-minute job."""
    if not settings.PANEL_COUNTERS:
        return
    try:
        row = json.dumps(sample())
        pipe = get_redis().pipeline(transaction=False)
        pipe.lpush(_SAMPLES, row)
        pipe.ltrim(_SAMPLES, 0, _KEEP_SAMPLES - 1)
        pipe.execute()
    except Exception:  # noqa: BLE001
        logger.warning("Timings not kept")


def samples() -> list[dict]:
    try:
        return [json.loads(row) for row in reversed(get_redis().lrange(_SAMPLES, 0, _KEEP_SAMPLES - 1))]
    except Exception:  # noqa: BLE001
        return []


def _routes() -> list[dict]:
    """The API's slowest routes today, by average time."""
    try:
        fields = get_redis().hgetall(routes_key(timezone.localdate()))
    except Exception:  # noqa: BLE001
        return []
    rows = []
    for field, count in fields.items():
        route, _, what = field.rpartition("|")
        if what == "n":
            rows.append({"route": route, "count": int(count), "ms": round(int(fields.get(f"{route}|ms", 0)) / int(count))})
    return sorted(rows, key=lambda row: -row["ms"])[:20]


def _at_most(row: dict, share: float) -> int | None:
    """The time group that ``share`` of the day's requests stayed within."""
    counts = [(step, int(row.get(f"le:{step}", 0))) for step in STEPS_MS]
    total = sum(count for _, count in counts)
    seen = 0
    for step, count in counts:
        seen += count
        if total and seen >= total * share:
            return min(step, 10_000)
    return None


def _worker() -> dict:
    try:
        seen = get_redis().get(uptime._BEAT)
    except Exception:  # noqa: BLE001
        seen = None
    age = time.time() - int(seen) if seen else None
    return {"ok": age is not None and age < uptime.WORKER_LATE_S, "seconds_ago": round(age) if age is not None else None}


def _backup() -> dict:
    """Age of the newest dump. Asking the bucket is slow, so it is kept."""
    if not backups.configured():
        return {"configured": False}
    try:
        kept = get_redis().get(_BACKUP)
        if kept:
            return json.loads(kept)
    except Exception:  # noqa: BLE001
        kept = None
    try:
        answer = {"configured": True, "ok": True, "hours": round(backups.check_age(), 1)}
    except backups.BackupError as error:
        answer = {"configured": True, "ok": False, "problem": str(error)}
    except Exception:  # noqa: BLE001 — bucket unreachable; no detail, it can hold names
        logger.warning("Backup age unknown", exc_info=True)
        answer = {"configured": True, "ok": False, "problem": "The backup storage did not answer."}
    try:
        get_redis().set(_BACKUP, json.dumps(answer), ex=_BACKUP_FRESH_S)
    except Exception:  # noqa: BLE001
        logger.debug("Backup age not kept")
    return answer


def _requests() -> list[dict]:
    today = timezone.localdate()
    days = [today - timedelta(days=back) for back in range(_REQUEST_DAYS - 1, -1, -1)]
    try:
        pipe = get_redis().pipeline(transaction=False)
        for day in days:
            pipe.hgetall(day_key(day))
        rows = pipe.execute()
    except Exception:  # noqa: BLE001
        return []
    result = []
    for day, row in zip(days, rows, strict=True):
        count = int(row.get("all", 0))
        result.append(
            {
                "day": day.isoformat(),
                "all": count,
                "failed": int(row.get("failed", 0)),
                "limited": int(row.get("limited", 0)),
                "ms": round(int(row.get("ms", 0)) / count) if count else 0,
                "half": _at_most(row, 0.5),
                "most": _at_most(row, 0.95),
            }
        )
    return result


def remember_error(report: dict) -> None:
    """Keep the latest unhandled errors (code positions only, see core.alerts)."""
    if not settings.PANEL_COUNTERS:
        return
    try:
        kept = {key: report[key] for key in ("error", "where", "origin", "version", "time")}
        pipe = get_redis().pipeline(transaction=False)
        pipe.lpush(ERRORS, json.dumps({**kept, "frames": report["frames"][-8:]}))
        pipe.ltrim(ERRORS, 0, 49)
        pipe.execute()
    except Exception:  # noqa: BLE001
        logger.warning("Error not kept for the panel")


def errors() -> list[dict]:
    try:
        return [json.loads(row) for row in get_redis().lrange(ERRORS, 0, 49)]
    except Exception:  # noqa: BLE001
        return []


def clear_errors() -> None:
    get_redis().delete(ERRORS)


def report() -> dict:
    return {
        "version": __version__,
        "built_at": built_at(),
        "database": _database(),
        "store": _store(),
        "worker": _worker(),
        "backup": _backup(),
        "email": mail.available(),
        "error_mails": bool(mail.available() and settings.ADMIN_ALERT_EMAIL),
        "push": bool(vapid_keys()),
        "storage": "S3" if settings.DJANGO_USE_S3 else "Local disk",
        "app": _app(),
        "now": sample(),
        "samples": samples(),
        "routes": _routes(),
        "requests": _requests(),
        "errors": errors(),
    }
