"""Delivery status changes, retries, the sweep and the periodic heartbeat."""

from datetime import timedelta
from unittest import mock

from django.utils import timezone

from core.test_helpers import make_user
from notifications.models import Notification
from tasks import controls, notifications_tasks
from tasks.huey_app import huey
from tasks.notifications_tasks import (
    MAX_ATTEMPTS,
    RETENTION_DAYS,
    STALE_MINUTES,
    SWEEP_MAX_ATTEMPTS,
    send_notification,
    sweep_notifications,
    sweep_notifications_task,
)
from tasks.test_controls_and_status import QueueTestCase

DELIVER = "notifications.services.deliver_notification"


class _Rows(QueueTestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user("push@example.com")

    def row(self, status="PENDING", age=timedelta(0), **extra):
        row = Notification.objects.create(
            user=self.user, event="announcement", title="t", url="/", status=status, **extra
        )
        then = timezone.now() - age
        Notification.objects.filter(pk=row.pk).update(created_at=then, updated_at=then)
        return row


class SendTests(_Rows):
    def send(self, row, outcome):
        with mock.patch(DELIVER, return_value=outcome) as deliver:
            result = send_notification.call_local(row.pk)
        row.refresh_from_db()
        return result, deliver

    def test_sent(self):
        row = self.row()
        self.send(row, ("SENT", "2"))
        self.assertEqual((row.status, row.delivered, row.attempts), ("SENT", 2, 1))
        self.assertIsNotNone(row.sent_at)

    def test_skipped(self):
        row = self.row()
        self.send(row, ("SKIPPED", "disabled by preference"))
        self.assertEqual((row.status, row.last_error), ("SKIPPED", "disabled by preference"))

    def test_failure_retries_then_gives_up(self):
        row = self.row()
        for attempt in range(1, MAX_ATTEMPTS):
            self.send(row, ("FAILED", "x" * 900))
            self.assertEqual((row.status, row.attempts, len(row.last_error)), ("PENDING", attempt, 300))
        # Each retry is queued with a delay.
        self.assertEqual(len(huey.pending()), MAX_ATTEMPTS - 1)
        self.assertTrue(all(task.eta for task in huey.pending()))
        self.send(row, ("FAILED", "gone"))
        self.assertEqual((row.status, row.attempts), ("FAILED", MAX_ATTEMPTS))
        self.assertEqual(len(huey.pending()), MAX_ATTEMPTS - 1)

    def test_delivered_rows_are_never_sent_twice(self):
        for status in ("SENT", "SKIPPED"):
            _, deliver = self.send(self.row(status), ("SENT", "1"))
            deliver.assert_not_called()

    def test_deleted_row(self):
        self.assertEqual(send_notification.call_local(10**9)["status"], "missing")


class SweepTests(_Rows):
    STALE = timedelta(minutes=STALE_MINUTES + 1)

    def queued(self):
        return sorted(task.args[0] for task in huey.pending())

    def test_requeues_only_stale_rows_with_attempts_left(self):
        lost = self.row(age=self.STALE)
        failed = self.row("FAILED", age=self.STALE, attempts=SWEEP_MAX_ATTEMPTS - 1)
        self.row()  # fresh
        self.row("FAILED", age=self.STALE, attempts=SWEEP_MAX_ATTEMPTS)
        self.row("SENT", age=self.STALE)
        summary = sweep_notifications()
        self.assertEqual(summary["requeued"], 2)
        self.assertEqual(self.queued(), sorted([lost.pk, failed.pk]))
        # Running again at once must not queue them a second time.
        self.assertEqual(sweep_notifications()["requeued"], 0)

    def test_prunes_only_old_delivered_rows(self):
        old = timedelta(days=RETENTION_DAYS + 1)
        self.row("SENT", age=old)
        self.row("SKIPPED", age=old)
        keep = {
            self.row("SENT", age=timedelta(days=RETENTION_DAYS - 1)).pk,
            self.row("FAILED", age=old, attempts=SWEEP_MAX_ATTEMPTS).pk,
        }
        self.assertEqual(sweep_notifications()["pruned"], 2)
        self.assertEqual(set(Notification.objects.values_list("pk", flat=True)), keep)

    def test_paused_queue_keeps_rows_pending(self):
        row = self.row("FAILED", age=self.STALE)
        controls.set_paused(True)
        self.assertEqual(sweep_notifications()["requeued"], 0)
        row.refresh_from_db()
        self.assertEqual((row.status, self.queued()), ("FAILED", []))

    def test_periodic_task_beats_checks_and_sweeps(self):
        with mock.patch("core.uptime.beat") as beat, mock.patch("core.uptime.check_if_due") as check:
            with mock.patch.object(notifications_tasks, "sweep_notifications", return_value={"ok": 1}) as sweep:
                self.assertEqual(sweep_notifications_task.call_local(), {"ok": 1})
        beat.assert_called_once_with()
        check.assert_called_once_with()
        sweep.assert_called_once_with()
