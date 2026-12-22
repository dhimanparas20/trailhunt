"""Background-jobs dashboard for the super admin, inside /admin.

GET  /admin/tasks/          — queue snapshot, controls, notification ledger
GET  /admin/tasks/?json=1   — the same snapshot as JSON (auto-refresh polling)
GET  /admin/tasks/?job=<id> — one job's status as JSON (inspect dialog)
POST /admin/tasks/          — actions (superuser only):
       pause / resume / flush_queue / cancel_job / resume_job /
       run_sweep / requeue_notification / cancel_notification

Pause semantics: Huey's consumer can only be signalled inside its own
container, so "pause" is an application-level gate (tasks.controls) — new
jobs stop entering the queue, in-flight work drains, and nothing is lost
because every notification is a durable Postgres row.
"""

import logging

from django.contrib import admin, messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import path
from django.utils import timezone
from django.views.decorators.http import require_POST

logger = logging.getLogger(__name__)

_Patched = False


def _notification_stats() -> dict:
    """Delivery ledger counters + 24h throughput."""
    from datetime import timedelta

    from django.db.models import Count, Q

    from notifications.models import Notification

    day_ago = timezone.now() - timedelta(hours=24)
    # The dashboard polls this: one scan covers the totals and the 24h count.
    counts = {
        row["status"]: row
        for row in Notification.objects.order_by()
        .values("status")
        .annotate(total=Count("id"), last_24h=Count("id", filter=Q(created_at__gte=day_ago)))
    }
    by_status = {status: row["total"] for status, row in counts.items()}
    sent_24h = counts.get(Notification.Status.SENT, {}).get("last_24h", 0)
    attempted = by_status.get(Notification.Status.SENT, 0) + by_status.get(
        Notification.Status.FAILED, 0
    )
    # Avg enqueue→sent latency over the last 200 delivered rows (Python-side:
    # Avg() on datetime differences isn't portable across backends).
    # Newest by primary key, so no sort over an unindexed ``sent_at``.
    finished = list(
        Notification.objects.exclude(sent_at=None).order_by("-pk").values_list("created_at", "sent_at")[:200]
    )
    total_seconds = sum((sent_at - created_at).total_seconds() for created_at, sent_at in finished)
    return {
        "by_status": by_status,
        "pending": by_status.get(Notification.Status.PENDING, 0),
        "sent": by_status.get(Notification.Status.SENT, 0),
        "failed": by_status.get(Notification.Status.FAILED, 0),
        "skipped": by_status.get(Notification.Status.SKIPPED, 0),
        "sent_24h": sent_24h,
        "success_rate": round(100 * by_status.get(Notification.Status.SENT, 0) / attempted) if attempted else None,
        "avg_latency_s": round(total_seconds / len(finished), 1) if finished else None,
    }


def _ledger_rows(limit: int = 25) -> list[dict]:
    """Latest notification ledger rows for the table + JSON payload."""
    from notifications.models import Notification

    rows = (
        Notification.objects.select_related("user__profile")
        .only(
            "event", "title", "status", "attempts", "delivered", "last_error", "task_id", "created_at", "sent_at",
            "user__email", "user__first_name", "user__last_name", "user__profile__display_name",
        )
        .order_by("-pk")[:limit]
    )
    return [
        {
            "pk": row.pk,
            "user": row.user.display_name,
            "event": row.event,
            "title": row.title,
            "status": row.status,
            "attempts": row.attempts,
            "delivered": row.delivered,
            "last_error": row.last_error,
            "task_id": row.task_id,
            "created_at": timezone.localtime(row.created_at).isoformat(timespec="seconds"),
            "sent_at": (
                timezone.localtime(row.sent_at).isoformat(timespec="seconds") if row.sent_at else None
            ),
        }
        for row in rows
    ]


def _snapshot() -> dict:
    """Everything the dashboard needs: queue, store, gate, ledger."""
    from core.redis_util import redis_health
    from tasks import controls
    from tasks.tasks import list_active_jobs

    return {
        **list_active_jobs(),
        "paused": controls.is_paused(),
        "store": redis_health(),
        "notifications": _notification_stats(),
        "ledger": _ledger_rows(),
    }


@staff_member_required
def jobs_view(request):
    """GET /admin/tasks/ — the super admin's queue + job control room."""
    if not request.user.is_superuser:
        raise PermissionDenied("Superusers only.")
    if request.GET.get("job"):
        from tasks.tasks import get_task_status

        return JsonResponse(get_task_status(request.GET["job"].strip()))
    if request.GET.get("json") == "1":
        return JsonResponse(_snapshot())
    context = {**admin.site.each_context(request), "title": "Background jobs", "data": _snapshot()}
    return render(request, "core/jobs.html", context)


@staff_member_required
@require_POST
def jobs_action(request):
    """POST /admin/tasks/ — queue controls. Superusers only."""
    if not request.user.is_superuser:
        raise PermissionDenied("Superusers only.")
    from notifications.models import Notification
    from tasks import controls
    from tasks.huey_app import huey
    from tasks.notifications_tasks import sweep_notifications
    from tasks.tasks import stop_task

    action = request.POST.get("action", "")
    task_id = (request.POST.get("task_id") or "").strip()
    pk = (request.POST.get("pk") or "").strip()

    def back():
        return redirect("admin:admin-tasks")

    if action == "pause":
        controls.set_paused(True)
        messages.warning(request, "Queue paused — new jobs stay PENDING until resumed.")
        logger.info("Jobs queue paused by %s", request.user)
        return back()
    if action == "resume":
        controls.set_paused(False)
        messages.success(request, "Queue resumed — pending rows re-enter within one sweep.")
        logger.info("Jobs queue resumed by %s", request.user)
        return back()
    if action == "flush_queue":
        huey.flush()
        messages.warning(request, "Queue flushed — durable rows are re-queued by the sweep.")
        logger.warning("Jobs queue flushed by %s", request.user)
        return back()
    if action == "cancel_job" and task_id:
        result = stop_task(task_id, revoke_once=False)
        messages.warning(request, f"Job {task_id[:8]}…: {result['note']}")
        logger.info("Job %s revoked by %s", task_id, request.user)
        return back()
    if action == "resume_job" and task_id:
        restored = huey.restore_by_id(task_id)
        messages.success(request, f"Job {task_id[:8]}… un-revoked." if restored else "Job was not revoked.")
        return back()
    if action == "run_sweep":
        summary = sweep_notifications()
        messages.success(
            request,
            f"Sweep done: requeued {summary['requeued']}, pruned {summary['pruned']}.",
        )
        logger.info("Manual notification sweep by %s: %s", request.user, summary)
        return back()
    if action == "requeue_notification" and pk.isdigit():
        from tasks.notifications_tasks import requeue_notification

        row = Notification.objects.filter(pk=int(pk)).exclude(
            status__in=(Notification.Status.SENT, Notification.Status.SKIPPED)
        ).first()
        if row is None:
            messages.error(request, "That notification is already delivered or skipped.")
            return back()
        Notification.objects.filter(pk=row.pk).update(status=Notification.Status.PENDING)
        requeue_notification(row)
        messages.success(request, f"Notification #{row.pk} re-queued.")
        return back()
    if action == "cancel_notification" and pk.isdigit():
        updated = Notification.objects.filter(pk=int(pk), status=Notification.Status.PENDING).update(
            status=Notification.Status.SKIPPED, last_error="cancelled by admin"
        )
        messages.warning(request, "Notification will not be retried." if updated else "Only PENDING rows can be cancelled.")
        return back()
    messages.error(request, "Unknown action.")
    return back()


def register_jobs() -> None:
    """Attach /admin/tasks/ by extending the admin site URL table once."""
    global _Patched
    if _Patched:
        return

    original_get_urls = admin.site.get_urls

    def get_urls():
        urls = original_get_urls()
        return [
            path("tasks/", jobs_view, name="admin-tasks"),
            path("tasks/action/", jobs_action, name="admin-tasks-action"),
        ] + urls

    admin.site.get_urls = get_urls
    _Patched = True
    logger.info("Admin jobs dashboard registered at /admin/tasks/")
