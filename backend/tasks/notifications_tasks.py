"""Web-push delivery tasks (Huey).

Every notification is a durable Postgres row (``notifications.Notification``)
before anything is queued; Huey only carries the row id. Delivery is
best-effort with capped retries, and a periodic sweep re-enqueues PENDING
rows that went stale (worker down, lost queue message) and FAILED rows that
still have attempts left — so a dead worker costs a delay, never a lost
notification. Old SENT/SKIPPED rows are pruned on the same sweep.
"""

import logging

from huey import crontab

from tasks.huey_app import huey

logger = logging.getLogger(__name__)

# In-task attempts before a row is marked FAILED (delays: 60s, 120s).
MAX_ATTEMPTS = 3
# The sweep stops re-queueing beyond this many total attempts.
SWEEP_MAX_ATTEMPTS = 5
# Stale PENDING rows older than this are assumed lost and re-queued.
STALE_MINUTES = 10
# Delivered/skipped rows are pruned after this many days.
RETENTION_DAYS = 90


@huey.task()
def send_notification(notification_pk: int) -> dict:
    """Deliver one stored notification to every browser subscription of its user.

    Status transitions: SENT (at least one endpoint accepted), SKIPPED
    (preference off / no subscriptions), PENDING with a scheduled retry on
    failure, FAILED once ``MAX_ATTEMPTS`` is exhausted. Idempotent for rows
    that are already SENT/SKIPPED, so double-enqueued messages are harmless.
    """
    from django.utils import timezone

    from notifications.models import Notification
    from notifications.services import deliver_notification

    row = Notification.objects.filter(pk=notification_pk).first()
    if row is None:
        return {"notification": notification_pk, "status": "missing"}
    if row.status in (Notification.Status.SENT, Notification.Status.SKIPPED):
        return {"notification": row.pk, "status": row.status}

    def _label() -> str:
        """Ids only: no names or trip titles in the logs."""
        return f"{row.event} -> user_id={row.user_id} [id={row.pk}]"

    # Several workers run: whoever counts this attempt up is the one to send.
    claimed = Notification.objects.filter(pk=row.pk, attempts=row.attempts, status=row.status).update(
        attempts=row.attempts + 1, updated_at=timezone.now()
    )
    if not claimed:
        return {"notification": row.pk, "status": "taken"}
    row.refresh_from_db()

    status, detail = deliver_notification(row)
    if status == Notification.Status.SENT:
        Notification.objects.filter(pk=row.pk).update(
            status=Notification.Status.SENT,
            delivered=int(detail or 0),
            sent_at=timezone.now(),
            last_error="",
        )
        logger.info("Push sent: %s endpoints=%s", _label(), detail)
        return {"notification": row.pk, "status": Notification.Status.SENT}
    if status == Notification.Status.SKIPPED:
        Notification.objects.filter(pk=row.pk).update(
            status=Notification.Status.SKIPPED, last_error=detail[:300]
        )
        logger.info("Push skipped: %s reason=%s", _label(), detail)
        return {"notification": row.pk, "status": Notification.Status.SKIPPED}

    # Delivery failed: retry with a growing delay, or park as FAILED.
    if row.attempts >= MAX_ATTEMPTS:
        Notification.objects.filter(pk=row.pk).update(
            status=Notification.Status.FAILED, last_error=detail[:300]
        )
        logger.warning("Push FAILED after %s attempts: %s error=%s", row.attempts, _label(), detail[:120])
        return {"notification": row.pk, "status": Notification.Status.FAILED}

    Notification.objects.filter(pk=row.pk).update(last_error=detail[:300])
    delay = 60 * row.attempts
    try:
        send_notification.schedule(args=(row.pk,), delay=delay)
        logger.info("Push failed (attempt %s/%s): %s — retry in %ss", row.attempts, MAX_ATTEMPTS, _label(), delay)
    except Exception:  # noqa: BLE001 — queue down: row stays PENDING for the sweep
        logger.warning("Retry scheduling failed for id=%s (sweep will requeue)", row.pk)
    return {"notification": row.pk, "status": Notification.Status.PENDING}


def requeue_notification(row) -> bool:
    """Queue a stored notification for delivery; True when enqueued.

    Never raises: with the queue unreachable the row keeps its PENDING
    status and the periodic sweep tries again later. Honors the admin
    pause gate (tasks.controls) — new jobs stay PENDING until resume.
    """
    from tasks import controls

    if controls.is_paused():
        logger.info("Queue paused; notification id=%s stays PENDING", row.pk)
        return False
    try:
        handle = send_notification(row.pk)
    except Exception:  # noqa: BLE001
        logger.warning("Enqueue failed for notification id=%s (sweep will retry)", row.pk)
        return False
    task_id = str(getattr(handle, "id", "") or getattr(getattr(handle, "task", None), "id", "") or "")
    if task_id:
        from notifications.models import Notification

        Notification.objects.filter(pk=row.pk).update(task_id=task_id[:64])
    return True


@huey.periodic_task(crontab(minute="*/5"))
def sweep_notifications_task() -> dict:
    """Cron wrapper: recovery + retention sweep every 5 minutes.

    Also the worker's heartbeat and the status check behind /uptime.
    """
    from core import uptime
    from panel import health

    uptime.beat()
    uptime.check_if_due()
    health.keep_sample()
    return sweep_notifications()


def sweep_notifications() -> dict:
    """Re-queue stuck notifications and prune old delivered ones.

    Recovery: PENDING rows older than ``STALE_MINUTES`` (worker was down or
    the queue message was lost) and FAILED rows below ``SWEEP_MAX_ATTEMPTS``
    go back to the queue. Retention: SENT/SKIPPED rows older than
    ``RETENTION_DAYS`` are deleted.
    """
    from datetime import timedelta

    from django.utils import timezone

    from notifications.models import Notification

    now = timezone.now()
    stale_cutoff = now - timedelta(minutes=STALE_MINUTES)
    retention_cutoff = now - timedelta(days=RETENTION_DAYS)

    pruned, _ = Notification.objects.filter(
        status__in=(Notification.Status.SENT, Notification.Status.SKIPPED),
        created_at__lt=retention_cutoff,
    ).delete()

    from tasks import controls

    paused = controls.is_paused()
    stuck = list(
        Notification.objects.filter(
            status__in=(Notification.Status.PENDING, Notification.Status.FAILED),
            attempts__lt=SWEEP_MAX_ATTEMPTS,
            updated_at__lt=stale_cutoff,
        )
    )
    requeued = 0
    for row in stuck:
        if paused:
            break  # keep rows PENDING while the queue is paused
        # Stamp updated_at (update() skips auto_now): otherwise the next sweep
        # sees the row as still stale and queues it a second time.
        Notification.objects.filter(pk=row.pk).update(status=Notification.Status.PENDING, updated_at=now)
        if requeue_notification(row):
            requeued += 1

    if stuck or pruned:
        logger.info("Notification sweep: requeued=%s pruned=%s stuck_candidates=%s", requeued, pruned, len(stuck))
    return {"requeued": requeued, "pruned": pruned, "candidates": len(stuck)}
