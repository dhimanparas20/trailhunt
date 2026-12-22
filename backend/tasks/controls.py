"""Queue controls shared by the jobs dashboard and the task layer.

Huey's consumer can only be paused by signals inside its own container, so
"pause" here is an application-level gate: a Redis flag that stops NEW jobs
from entering the queue (running/queued ones drain naturally). Because
every notification is a durable Postgres row first, pausing never loses a
job — rows stay PENDING and the sweep re-enqueues them after resume.
"""

import logging

logger = logging.getLogger(__name__)

PAUSE_KEY = "trailhunt:huey:paused"


def is_paused() -> bool:
    """True when new jobs should not enter the queue. Never raises."""
    from core.redis_util import get_redis

    try:
        return bool(get_redis().get(PAUSE_KEY))
    except Exception:  # noqa: BLE001 — gate must never break callers
        logger.warning("Pause flag unreadable; treating queue as running")
        return False


def set_paused(value: bool) -> bool:
    """Set/clear the pause flag; returns the resulting state. Never raises."""
    from core.redis_util import get_redis

    try:
        if value:
            get_redis().set(PAUSE_KEY, "1")
        else:
            get_redis().delete(PAUSE_KEY)
        return value
    except Exception:  # noqa: BLE001
        logger.warning("Pause flag write failed (queue state unchanged)")
        return is_paused()
