"""The admin log: every change made in the panel ends up here."""

import logging

from .models import AdminLog

logger = logging.getLogger(__name__)


def audit(request, action: str, *, kind: str = "", object_id: int | None = None, detail: str = "") -> None:
    """Never put a person's name, address or message text in here."""
    AdminLog.objects.create(
        actor=request.user, action=action[:80], kind=kind, object_id=object_id, detail=detail[:300]
    )
    logger.info("Admin action by user_id=%s: %s %s", request.user.pk, action, f"{kind} #{object_id}" if object_id else "")
