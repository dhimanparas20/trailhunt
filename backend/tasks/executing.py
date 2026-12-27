"""Track Huey tasks currently executing on workers.

Huey removes a message from the pending queue when a worker dequeues it, so
``pending()`` / ``scheduled()`` never show in-flight work. This module
mirrors start/end via ``pre_execute`` / ``post_execute`` into a Redis hash
that ``list_active_jobs`` and ``get_task_status`` can read from any process
(Django admin, shell, other workers). Stale entries (crashed workers) are
pruned by age when listing or looking up.
"""

import json
import logging
from datetime import UTC, datetime
from typing import Any

from django.db import close_old_connections

from core.redis_util import get_redis
from tasks.huey_app import huey

logger = logging.getLogger(__name__)

REDIS_HASH_KEY = "trailhunt:huey:executing"
# Drop leftovers if a worker dies mid-job (push delivery is fast; anything
# older than an hour is a crash remnant).
STALE_SECONDS = 3600

_hooks_registered = False


def _now_iso() -> str:
    """Current UTC time as ISO-8601."""
    return datetime.now(UTC).isoformat()


def _json_safe(value: Any) -> Any:
    """Coerce task args/kwargs into JSON-serializable forms."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    return str(value)


def _parse_started_at(raw: str | None) -> datetime | None:
    """Parse an ISO started_at string to aware UTC datetime (None on bad input)."""
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _is_stale(row: dict, *, stale_seconds: int) -> bool:
    """True when the executing row is older than the stale threshold."""
    started = _parse_started_at(row.get("started_at"))
    if started is None:
        return True
    age = (datetime.now(UTC) - started).total_seconds()
    return age > stale_seconds


def mark_started(task: Any) -> None:
    """Record that a worker has begun executing ``task``."""
    task_id = getattr(task, "id", None)
    if not task_id:
        return
    payload = {
        "id": str(task_id),
        "name": str(getattr(task, "name", None) or type(task).__name__),
        "queue": "executing",
        "args": _json_safe(getattr(task, "args", None) or ()),
        "kwargs": _json_safe(getattr(task, "kwargs", None) or {}),
        "retries": getattr(task, "retries", None),
        "started_at": _now_iso(),
        "revoked": False,
    }
    try:
        get_redis().hset(REDIS_HASH_KEY, str(task_id), json.dumps(payload))
    except Exception as exc:  # noqa: BLE001 — tracking must never break jobs
        logger.warning("executing mark_started failed id=%s: %s", task_id, exc)


def mark_finished(task: Any) -> None:
    """Clear the executing record after a worker finishes ``task``."""
    task_id = getattr(task, "id", None)
    if not task_id:
        return
    try:
        get_redis().hdel(REDIS_HASH_KEY, str(task_id))
    except Exception as exc:  # noqa: BLE001
        logger.warning("executing mark_finished failed id=%s: %s", task_id, exc)


def get_executing(task_id: str, *, stale_seconds: int = STALE_SECONDS) -> dict | None:
    """Return the executing snapshot for ``task_id`` if still active."""
    try:
        raw = get_redis().hget(REDIS_HASH_KEY, str(task_id))
    except Exception as exc:  # noqa: BLE001
        logger.warning("executing get_executing failed id=%s: %s", task_id, exc)
        return None
    if not raw:
        return None
    try:
        row = json.loads(raw)
    except json.JSONDecodeError:
        _safe_hdel(str(task_id))
        return None
    if not isinstance(row, dict) or _is_stale(row, stale_seconds=stale_seconds):
        _safe_hdel(str(task_id))
        return None
    row["queue"] = "executing"
    row["id"] = str(task_id)
    try:
        row["revoked"] = bool(huey.is_revoked(task_id))
    except Exception:  # noqa: BLE001
        row["revoked"] = False
    return row


def list_executing(*, stale_seconds: int = STALE_SECONDS) -> list[dict]:
    """List jobs currently marked as executing (prunes stale leftovers)."""
    try:
        mapping = get_redis().hgetall(REDIS_HASH_KEY)
    except Exception as exc:  # noqa: BLE001
        logger.warning("executing list_executing failed: %s", exc)
        raise

    rows: list[dict] = []
    stale_ids: list[str] = []
    for task_id, raw in (mapping or {}).items():
        try:
            row = json.loads(raw)
        except json.JSONDecodeError:
            stale_ids.append(str(task_id))
            continue
        if not isinstance(row, dict) or _is_stale(row, stale_seconds=stale_seconds):
            stale_ids.append(str(task_id))
            continue
        row["queue"] = "executing"
        row["id"] = str(task_id)
        try:
            row["revoked"] = bool(huey.is_revoked(task_id))
        except Exception:  # noqa: BLE001
            row["revoked"] = False
        rows.append(row)

    if stale_ids:
        _safe_hdel(*stale_ids)

    rows.sort(key=lambda r: r.get("started_at") or "")
    return rows


def _safe_hdel(*task_ids: str) -> None:
    """Delete hash entries, ignoring store errors."""
    try:
        get_redis().hdel(REDIS_HASH_KEY, *task_ids)
    except Exception:  # noqa: BLE001
        pass


def _fresh_connection() -> None:
    """Worker threads live long: drop a database connection that is too old or
    broken, or every later job would fail on it."""
    if not huey.immediate:
        close_old_connections()


def register_hooks() -> None:
    """Register Huey pre/post_execute hooks once (idempotent per process)."""
    global _hooks_registered
    if _hooks_registered:
        return

    @huey.pre_execute(name="track_executing_start")
    def _track_executing_start(task: Any) -> None:
        _fresh_connection()
        mark_started(task)

    @huey.post_execute(name="track_executing_end")
    def _track_executing_end(task: Any, task_value: Any, exc: BaseException | None) -> None:
        del task_value, exc
        mark_finished(task)
        _fresh_connection()

    _hooks_registered = True
