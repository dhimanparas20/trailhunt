"""Nightly clean-up of rows nothing reads any more."""

import logging
from datetime import timedelta

from django.conf import settings
from django.core.management import call_command
from django.utils import timezone

from core import alerts

logger = logging.getLogger(__name__)

API_LOG_DAYS = 14
FAILED_NOTIFICATION_DAYS = 90
INTEREST_DAYS = 90  # the popular list looks back 7
VISIT_DAYS = 180  # the panel shows 90 days, compared with the 90 before
ADMIN_LOG_DAYS = 730


def _api_logs() -> None:
    if settings.DRF_API_LOGGER_DATABASE:
        call_command("prune_api_logs", days=API_LOG_DAYS, verbosity=0)


def _failed_notifications() -> None:
    from notifications.models import Notification

    cutoff = timezone.now() - timedelta(days=FAILED_NOTIFICATION_DAYS)
    Notification.objects.filter(status=Notification.Status.FAILED, created_at__lt=cutoff).delete()


def _old_interest() -> None:
    from treks.models import TrekDailyInterest

    TrekDailyInterest.objects.filter(day__lt=timezone.localdate() - timedelta(days=INTEREST_DAYS)).delete()


def _old_visits() -> None:
    from panel.models import AdminLog, AdminSession, BlockedAddress, SiteEvent, TraceEvent

    now = timezone.now()
    SiteEvent.objects.filter(created_at__lt=now - timedelta(days=VISIT_DAYS)).delete()
    TraceEvent.objects.filter(kind=TraceEvent.Kind.LOGIN, at__lt=now - timedelta(days=VISIT_DAYS)).delete()
    AdminLog.objects.filter(created_at__lt=now - timedelta(days=ADMIN_LOG_DAYS)).delete()
    AdminSession.objects.filter(created_at__lt=now - timedelta(days=1)).delete()
    BlockedAddress.objects.filter(until__lt=now).delete()


STEPS = {
    "api logs": _api_logs,
    "expired tokens": lambda: call_command("flushexpiredtokens", verbosity=0),
    "expired sessions": lambda: call_command("clearsessions", verbosity=0),
    "failed notifications": _failed_notifications,
    "daily interest": _old_interest,
    "old visits": _old_visits,
}


def run() -> list[str]:
    """Run every step; one that fails does not stop the others. Returns the failures."""
    problems = []
    for name, step in STEPS.items():
        try:
            step()
        except Exception as exc:
            logger.exception("Maintenance step failed: %s", name)
            alerts.report(exc, where=f"maintenance: {name}")
            problems.append(name)
    logger.info("Maintenance done, failed steps: %s", problems or "none")
    return problems
