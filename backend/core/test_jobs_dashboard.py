"""/admin/tasks/: the super admin only, for reading and for every action."""

from unittest import mock

from core.test_helpers import make_user
from notifications.models import Notification
from tasks import controls
from tasks.huey_app import huey
from tasks.notifications_tasks import send_notification
from tasks.test_controls_and_status import QueueTestCase

PAGE = "/admin/tasks/"
ACTION = "/admin/tasks/action/"
ACTIONS = (
    "pause",
    "resume",
    "flush_queue",
    "cancel_job",
    "resume_job",
    "run_sweep",
    "requeue_notification",
    "cancel_notification",
)


class _Dashboard(QueueTestCase):
    def setUp(self):
        super().setUp()
        self.admin = make_user("root@example.com", is_staff=True, is_superuser=True)
        health = mock.patch("core.redis_util.redis_health", return_value={"ok": True})
        health.start()
        self.addCleanup(health.stop)

    def note(self, status=Notification.Status.PENDING, **extra):
        return Notification.objects.create(
            user=self.admin, event="announcement", title="t", url="/", status=status, **extra
        )

    def act(self, action, **data):
        response = self.client.post(ACTION, {"action": action, **data})
        self.assertRedirects(response, PAGE, fetch_redirect_response=False)
        return response


class AccessTests(_Dashboard):
    def test_everyone_but_the_super_admin_is_kept_out_of_every_action(self):
        row = self.note()
        task_id = send_notification(row.pk).id
        users = (
            (None, 302),
            (make_user("plain@example.com"), 302),
            (make_user("staff@example.com", is_staff=True), 403),
        )
        for user, status in users:
            self.client.logout()
            if user:
                self.client.force_login(user)
            for url in (PAGE, PAGE + "?json=1", PAGE + f"?job={task_id}"):
                with self.subTest(user=user, url=url):
                    self.assertEqual(self.client.get(url).status_code, status)
            for action in ACTIONS:
                with self.subTest(user=user, action=action):
                    response = self.client.post(ACTION, {"action": action, "task_id": task_id, "pk": row.pk})
                    self.assertEqual(response.status_code, status)
        self.assertFalse(controls.is_paused())
        self.assertEqual(len(huey.pending()), 1)
        self.assertFalse(huey.is_revoked(task_id))
        row.refresh_from_db()
        self.assertEqual(row.status, Notification.Status.PENDING)

    def test_actions_need_post(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(ACTION + "?action=pause").status_code, 405)
        self.assertFalse(controls.is_paused())

    def test_actions_need_a_csrf_token(self):
        client = self.client_class(enforce_csrf_checks=True)
        client.force_login(self.admin)
        self.assertEqual(client.post(ACTION, {"action": "pause"}).status_code, 403)
        self.assertFalse(controls.is_paused())


class ActionTests(_Dashboard):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)

    def test_page_and_json(self):
        self.note()
        task_id = send_notification(1).id
        self.assertEqual(self.client.get(PAGE).status_code, 200)
        data = self.client.get(PAGE + "?json=1").json()
        self.assertEqual((data["pending_count"], data["notifications"]["pending"], data["paused"]), (1, 1, False))
        self.assertEqual(self.client.get(PAGE + f"?job={task_id}").json()["status"], "pending")

    def test_pause_resume_flush(self):
        self.act("pause")
        self.assertTrue(controls.is_paused())
        self.act("resume")
        self.assertFalse(controls.is_paused())
        send_notification(1)
        self.act("flush_queue")
        self.assertEqual(huey.pending(), [])

    def test_cancel_and_resume_a_job(self):
        task_id = send_notification(1).id
        self.act("cancel_job", task_id=task_id)
        self.assertTrue(huey.is_revoked(task_id))
        self.act("resume_job", task_id=task_id)
        self.assertFalse(huey.is_revoked(task_id))

    def test_sweep(self):
        with mock.patch("tasks.notifications_tasks.sweep_notifications", return_value={"requeued": 0, "pruned": 0}) as run:
            self.act("run_sweep")
        run.assert_called_once_with()

    def test_requeue_only_what_was_not_delivered(self):
        failed = self.note(Notification.Status.FAILED)
        self.act("requeue_notification", pk=failed.pk)
        failed.refresh_from_db()
        self.assertEqual(failed.status, Notification.Status.PENDING)
        self.assertEqual(len(huey.pending()), 1)
        for status in (Notification.Status.SENT, Notification.Status.SKIPPED):
            row = self.note(status)
            self.act("requeue_notification", pk=row.pk)
            row.refresh_from_db()
            self.assertEqual(row.status, status)
        self.assertEqual(len(huey.pending()), 1)

    def test_cancel_only_pending_notifications(self):
        pending, sent = self.note(), self.note(Notification.Status.SENT)
        self.act("cancel_notification", pk=pending.pk)
        self.act("cancel_notification", pk=sent.pk)
        pending.refresh_from_db()
        sent.refresh_from_db()
        self.assertEqual((pending.status, sent.status), ("SKIPPED", "SENT"))

    def test_unknown_or_incomplete_actions_change_nothing(self):
        row = self.note()
        for action, data in (("drop", {}), ("cancel_job", {}), ("cancel_notification", {"pk": "1 or 1=1"})):
            with self.subTest(action):
                self.act(action, **data)
        row.refresh_from_db()
        self.assertEqual(row.status, "PENDING")
        self.assertFalse(controls.is_paused())
