"""Email the admins about unhandled errors (web requests and Huey tasks).

The report is built from the code only: exception class, route pattern or task
name, and stack frames. No exception message (database errors quote row
values), no URL, query string, headers, body or local variables.
"""

import hashlib
import logging
import threading
import time
import traceback
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from core.redis_util import get_redis
from core.version import __version__

logger = logging.getLogger(__name__)

# One mail per error signature in this window, and a cap over all errors.
REPEAT_SECONDS = 3600
MAX_PER_HOUR = 20
_MAX_FRAMES = 30

# Stand-in for the store when it is down, which is when alerts matter most.
_local_seen: dict[str, float] = {}


def _path(filename: str) -> str:
    path = filename.replace("\\", "/")
    base = str(settings.BASE_DIR).replace("\\", "/")
    if path.startswith(base):
        return path[len(base) + 1 :]
    if "site-packages/" in path:
        return path.split("site-packages/")[-1]
    return Path(path).name


def _claim(signature: str) -> bool:
    try:
        store = get_redis()
        if not store.set(f"alert:seen:{signature}", "1", ex=REPEAT_SECONDS, nx=True):
            return False
        hour_key = f"alert:hour:{int(time.time()) // 3600}"
        count = store.incr(hour_key)
        store.expire(hour_key, 3600)
        return count <= MAX_PER_HOUR
    except Exception:  # noqa: BLE001
        now = time.time()
        for key, seen in list(_local_seen.items()):
            if now - seen >= REPEAT_SECONDS:
                del _local_seen[key]
        if signature in _local_seen or len(_local_seen) >= MAX_PER_HOUR:
            return False
        _local_seen[signature] = now
        return True


def build_report(exc: BaseException, *, where: str) -> tuple[str, dict]:
    frames = traceback.extract_tb(exc.__traceback__)
    lines = [f'{_path(f.filename)}:{f.lineno} in {f.name}: {f.line or ""}' for f in frames[-_MAX_FRAMES:]]
    causes = []
    cause = exc.__cause__ or exc.__context__
    while cause is not None and len(causes) < 5:
        causes.append(type(cause).__name__)
        cause = cause.__cause__ or cause.__context__
    ours = [f for f in frames if not _path(f.filename).startswith((".", "django", "rest_framework", "huey"))]
    top = (ours or list(frames) or [None])[-1]
    origin = f"{_path(top.filename)}:{top.lineno}" if top else where
    signature = hashlib.sha256(f"{type(exc).__name__}|{origin}".encode()).hexdigest()[:24]
    return signature, {
        "error": f"{type(exc).__module__}.{type(exc).__name__}",
        "where": where,
        "origin": origin,
        "causes": causes,
        "frames": lines,
        "version": __version__,
        "time": timezone.now().isoformat(timespec="seconds"),
    }


def _dispatch(report: dict) -> None:
    from tasks.email_tasks import send_error_alert

    try:
        send_error_alert(report)
    except Exception:  # noqa: BLE001 — queue down: send from a thread instead
        logger.warning("Alert queue unreachable; sending directly")
        threading.Thread(target=send_error_alert.call_local, args=(report,), daemon=True).start()


def report(exc: BaseException | None, *, where: str) -> bool:
    """Queue an alert mail; True when one was queued. Never raises."""
    try:
        if exc is None:
            return False
        signature, data = build_report(exc, where=where)
        from panel.health import remember_error

        remember_error(data)
        if not (settings.EMAIL_ENABLED and settings.ADMIN_ALERT_EMAIL):
            return False
        if not _claim(signature):
            return False
        _dispatch(data)
        return True
    except Exception:  # noqa: BLE001 — alerting must not add a second failure
        logger.warning("Error alert could not be queued")
        return False


def on_request_exception(sender, request=None, **kwargs):
    """``got_request_exception`` receiver (connected in CoreConfig.ready)."""
    import sys

    match = getattr(request, "resolver_match", None)
    # The route pattern, never the path: join codes and slugs live in paths.
    where = f"{getattr(request, 'method', '?')} {match.route if match else '(unresolved)'}"
    report(sys.exc_info()[1], where=where)
