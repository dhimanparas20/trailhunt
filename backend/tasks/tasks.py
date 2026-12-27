"""Huey consumer entry + shared helpers; registers all domain tasks.

Consumer (compose ``huey`` service): ``huey_consumer tasks.tasks.huey``.

Helpers here (usable from the Django shell, admin or code):

* ``get_task_status(task_id)`` — pending / scheduled / executing / complete / failed
* ``stop_task(task_id)`` — revoke a queued job so the worker skips it
* ``list_active_jobs()`` — executing + pending + scheduled across the queue
"""

from datetime import UTC, datetime
from typing import Any

from huey.constants import EmptyData
from huey.utils import Error

# Side-effect imports: register periodic tasks on the shared instance.
from tasks import (  # noqa: F401
    alert_hooks,
    backup_tasks,
    email_tasks,
    image_tasks,
    maintenance_tasks,
    reminder_tasks,
)
from tasks.executing import get_executing, list_executing, register_hooks
from tasks.huey_app import huey
from tasks.notifications_tasks import (  # noqa: F401
    requeue_notification,
    sweep_notifications,
)

# Consumer + any importer of this module: track in-flight jobs in Redis.
register_hooks()

__all__ = [
    "huey",
    "get_task_status",
    "stop_task",
    "list_active_jobs",
    "requeue_notification",
    "sweep_notifications",
]


def _task_to_dict(task: Any, *, queue: str) -> dict:
    """Serialize a Huey task message from ``pending()`` / ``scheduled()``."""
    task_id = getattr(task, "id", None)
    eta = getattr(task, "eta", None)
    return {
        "id": str(task_id) if task_id is not None else None,
        "name": str(getattr(task, "name", None) or type(task).__name__),
        "queue": queue,
        "args": list(getattr(task, "args", None) or ()),
        "kwargs": dict(getattr(task, "kwargs", None) or {}),
        "retries": getattr(task, "retries", None),
        "eta": eta.isoformat() if hasattr(eta, "isoformat") else eta,
        "started_at": None,
        "revoked": bool(huey.is_revoked(task_id)) if task_id else False,
    }


def list_active_jobs() -> dict:
    """List Huey jobs across the shared queue: executing + pending + scheduled."""
    checked_at = datetime.now(UTC).isoformat()
    executing_rows: list[dict] = []
    pending_rows: list[dict] = []
    scheduled_rows: list[dict] = []
    errors: list[str] = []

    try:
        executing_rows = list_executing()
    except Exception as exc:  # noqa: BLE001
        errors.append(f"executing: {exc}")
    try:
        pending_rows = [_task_to_dict(task, queue="pending") for task in huey.pending()]
    except Exception as exc:  # noqa: BLE001
        errors.append(f"pending: {exc}")
    try:
        scheduled_rows = [_task_to_dict(task, queue="scheduled") for task in huey.scheduled()]
    except Exception as exc:  # noqa: BLE001
        errors.append(f"scheduled: {exc}")

    return {
        "ok": not errors,
        "checked_at": checked_at,
        "executing_count": len(executing_rows),
        "pending_count": len(pending_rows),
        "scheduled_count": len(scheduled_rows),
        "executing": executing_rows,
        "pending": pending_rows,
        "scheduled": scheduled_rows,
        "errors": errors,
    }


def get_task_status(task_id: str) -> dict:
    """Status of a Huey task by id: pending / scheduled / executing / complete / failed / not_found."""
    result: dict = {
        "id": task_id,
        "status": "not_found",
        "result": None,
        "checked_at": datetime.now(UTC).isoformat(),
    }

    raw = huey.get_raw(task_id, peek=True)
    if raw is not EmptyData:
        value = huey.serializer.deserialize(raw)
        if isinstance(value, Error):
            result["status"] = "failed"
            result["result"] = value.metadata
        else:
            result["status"] = "complete"
            result["result"] = value
        return result

    for task in huey.pending():
        if task.id == task_id:
            result["status"] = "pending"
            return result

    for task in huey.scheduled():
        if task.id == task_id:
            result["status"] = "scheduled"
            return result

    executing = get_executing(task_id)
    if executing is not None:
        result["status"] = "executing"
        result["result"] = executing
    return result


def stop_task(task_id: str, *, revoke_once: bool = True) -> dict:
    """Revoke a Huey task by id so the consumer will not (re)run it.

    Pending / scheduled jobs are skipped; a job already executing is not
    killed mid-flight (Huey has no hard cancel) — the revoke only blocks
    that id from starting or retrying afterwards.
    """
    checked_at = datetime.now(UTC).isoformat()
    before = get_task_status(task_id)
    status_before = before["status"]

    if status_before in ("complete", "failed"):
        return {
            "id": task_id,
            "stopped": False,
            "status_before": status_before,
            "revoked": bool(huey.is_revoked(task_id)),
            "note": f"Task already {status_before}; nothing to stop.",
            "checked_at": checked_at,
        }

    huey.revoke_by_id(task_id, revoke_once=revoke_once)
    revoked = bool(huey.is_revoked(task_id))

    if status_before in ("pending", "scheduled"):
        note = f"Revoked while {status_before}; consumer will skip this job."
    elif status_before == "executing":
        note = "Revoke flag set, but the job is already executing — it will finish; revoke only blocks retries."
    else:
        note = "Revoke flag set; the job will be skipped when the worker reaches it."
    return {
        "id": task_id,
        "stopped": revoked,
        "status_before": status_before,
        "revoked": revoked,
        "note": note,
        "checked_at": checked_at,
    }
