"""Notification tests: durable rows, Huey task transitions, sweep recovery."""

from datetime import timedelta
from unittest import mock

from django.test import override_settings
from django.utils import timezone

from core.test_helpers import APITestBase, FakeRedis
from notifications.models import MASTER, Notification, NotificationPreference, PushSubscription, VapidKey
from notifications.services import deliver_notification, notify

VAPID = {"public": "pub", "private": "priv", "subject": "mailto:test@trailhunt.in"}
ENDPOINT = "https://push.example.com/sub/1"


def add_subscription(user, endpoint=ENDPOINT):
    return PushSubscription.objects.create(
        user=user, endpoint=endpoint, p256dh="key", auth_key="auth"
    )


class NotifyTests(APITestBase):
    def test_disabled_push_writes_nothing(self):
        # WEBPUSH_DISABLE=True in settings_test: notify is a no-op.
        notify([self.host], "new_member", title="t", body="b")
        self.assertEqual(Notification.objects.count(), 0)

    @override_settings(WEBPUSH_DISABLE=False)
    def test_notify_creates_one_row_per_user(self):
        # No queue reachable: rows persist PENDING (sweep picks them up later).
        with mock.patch("core.redis_util.get_redis", return_value=FakeRedis()):
            notify(
                [self.host, self.participant, self.host],
                "new_member",
                title="x" * 200,
                body="y" * 400,
                url="/trek/x",
            )
        self.assertEqual(Notification.objects.count(), 2)  # deduped
        row = Notification.objects.first()
        self.assertEqual(row.status, Notification.Status.PENDING)
        self.assertEqual(row.event, "new_member")
        self.assertEqual(len(row.title), 80)  # payload caps preserved
        self.assertEqual(len(row.body), 180)

    def test_unknown_event_rejected(self):
        with self.assertRaises(ValueError):
            notify([self.host], "bogus_event", title="t", body="b")


class DeliverTests(APITestBase):
    def setUp(self):
        # Delivery runs in the worker and drops stale connections; inside a test
        # that would close the transaction the test lives in (seen on Postgres).
        patcher = mock.patch("notifications.services.close_old_connections")
        patcher.start()
        self.addCleanup(patcher.stop)
        VapidKey.objects.create(public_key="pub", private_key="priv")
        self.row = Notification.objects.create(
            user=self.host, event="chat_message", title="hi", body="hello", url="/trek/x"
        )

    def test_skipped_when_preference_off(self):
        NotificationPreference.objects.create(user=self.host, event="chat_message", enabled=False)
        with mock.patch("pywebpush.webpush") as push:
            status, detail = deliver_notification(self.row)
        self.assertEqual(status, Notification.Status.SKIPPED)
        self.assertIn("preference", detail)
        push.assert_not_called()

    def test_skipped_when_master_off(self):
        NotificationPreference.objects.create(user=self.host, event=MASTER, enabled=False)
        status, _ = deliver_notification(self.row)
        self.assertEqual(status, Notification.Status.SKIPPED)

    def test_skipped_without_subscriptions(self):
        status, detail = deliver_notification(self.row)
        self.assertEqual(status, Notification.Status.SKIPPED)
        self.assertIn("no registered browsers", detail)

    def test_sent_and_expiry_pruned(self):
        from pywebpush import WebPushException

        add_subscription(self.host)
        expired = add_subscription(self.host, "https://push.example.com/sub/2")

        class GoneException(WebPushException):
            def __init__(self):
                super().__init__("gone")
                self.response = type("R", (), {"status_code": 410})()

        def webpush(**kwargs):
            if "sub/2" in kwargs["subscription_info"]["endpoint"]:
                raise GoneException()

        with mock.patch("pywebpush.webpush", side_effect=webpush):
            status, detail = deliver_notification(self.row)
        self.assertEqual(status, Notification.Status.SENT)
        self.assertEqual(detail, "1")
        self.assertFalse(PushSubscription.objects.filter(pk=expired.pk).exists())
        self.assertTrue(PushSubscription.objects.filter(endpoint=ENDPOINT).exists())

    def test_failed_when_all_endpoints_error(self):
        from pywebpush import WebPushException

        add_subscription(self.host)

        class BadGateway(WebPushException):
            def __init__(self):
                super().__init__("bad gateway")
                self.response = type("R", (), {"status_code": 502})()

        with mock.patch("pywebpush.webpush", side_effect=BadGateway()):
            status, detail = deliver_notification(self.row)
        self.assertEqual(status, Notification.Status.FAILED)
        self.assertIn("bad gateway", detail)


class SendNotificationTaskTests(APITestBase):
    def setUp(self):
        self.row = Notification.objects.create(
            user=self.host, event="new_poll", title="poll", body="vote", url="/trek/x"
        )

    def _call(self):
        from tasks.notifications_tasks import send_notification

        return send_notification.call_local(self.row.pk)

    def test_marks_sent_and_is_idempotent(self):
        with mock.patch("notifications.services.deliver_notification", return_value=("SENT", "2")):
            result = self._call()
        self.assertEqual(result["status"], Notification.Status.SENT)
        self.row.refresh_from_db()
        self.assertEqual(self.row.status, Notification.Status.SENT)
        self.assertEqual(self.row.attempts, 1)
        self.assertEqual(self.row.delivered, 2)
        self.assertIsNotNone(self.row.sent_at)

        with mock.patch("notifications.services.deliver_notification") as deliver:
            self._call()  # already SENT — no re-delivery
        deliver.assert_not_called()

    def test_failure_keeps_pending_then_fails_at_max_attempts(self):
        from tasks import notifications_tasks

        with mock.patch("notifications.services.deliver_notification", return_value=("FAILED", "err")):
            with mock.patch.object(notifications_tasks.send_notification, "schedule") as schedule:
                result = self._call()
        self.assertEqual(result["status"], Notification.Status.PENDING)
        schedule.assert_called_once()
        self.row.refresh_from_db()
        self.assertEqual(self.row.status, Notification.Status.PENDING)
        self.assertIn("err", self.row.last_error)

        # Simulate the remaining attempts: MAX_ATTEMPTS reached → FAILED.
        with mock.patch("notifications.services.deliver_notification", return_value=("FAILED", "err")):
            with mock.patch.object(
                notifications_tasks, "MAX_ATTEMPTS", 1
            ):
                result = self._call()
        self.assertEqual(result["status"], Notification.Status.FAILED)
        self.row.refresh_from_db()
        self.assertEqual(self.row.status, Notification.Status.FAILED)

    def test_skipped_status_sticks(self):
        with mock.patch(
            "notifications.services.deliver_notification", return_value=("SKIPPED", "no registered browsers")
        ):
            result = self._call()
        self.assertEqual(result["status"], Notification.Status.SKIPPED)
        self.row.refresh_from_db()
        self.assertEqual(self.row.status, Notification.Status.SKIPPED)


class SweepTests(APITestBase):
    def _make_row(self, status, attempts=0, age_minutes=15):
        row = Notification.objects.create(
            user=self.host, event="announcement", title="t", body="b", status=status, attempts=attempts
        )
        Notification.objects.filter(pk=row.pk).update(
            updated_at=timezone.now() - timedelta(minutes=age_minutes)
        )
        row.refresh_from_db()
        return row

    def _sweep(self):
        from tasks.notifications_tasks import sweep_notifications

        return sweep_notifications()

    def test_requeues_stale_failed_row(self):
        self._make_row(Notification.Status.FAILED, attempts=1)
        with mock.patch("tasks.notifications_tasks.requeue_notification", return_value=True) as rq:
            summary = self._sweep()
        self.assertEqual(summary["candidates"], 1)
        self.assertEqual(summary["requeued"], 1)
        rq.assert_called_once()
        row = Notification.objects.first()
        self.assertEqual(row.status, Notification.Status.PENDING)

    def test_gives_up_beyond_sweep_max_attempts(self):
        from tasks import notifications_tasks

        row = self._make_row(Notification.Status.FAILED, attempts=notifications_tasks.SWEEP_MAX_ATTEMPTS)
        with mock.patch("tasks.notifications_tasks.requeue_notification") as rq:
            summary = self._sweep()
        self.assertEqual(summary["candidates"], 0)
        rq.assert_not_called()
        row.refresh_from_db()
        self.assertEqual(row.status, Notification.Status.FAILED)

    def test_prunes_old_delivered_rows(self):
        row = self._make_row(Notification.Status.SENT, age_minutes=60)
        Notification.objects.filter(pk=row.pk).update(
            created_at=timezone.now() - timedelta(days=91)
        )
        summary = self._sweep()
        self.assertEqual(summary["pruned"], 1)
        self.assertEqual(Notification.objects.count(), 0)

    def test_pause_gate_blocks_sweep(self):
        from tasks import controls

        self._make_row(Notification.Status.FAILED, attempts=1)
        fake = FakeRedis()
        fake.store[controls.PAUSE_KEY] = "1"
        with mock.patch("core.redis_util.get_redis", return_value=fake):
            summary = self._sweep()
        self.assertEqual(summary["requeued"], 0)
        row = Notification.objects.first()
        self.assertEqual(row.status, Notification.Status.FAILED)  # untouched


class ControlsTests(APITestBase):
    def test_pause_flag_roundtrip(self):
        from tasks import controls

        fake = FakeRedis()
        with mock.patch("core.redis_util.get_redis", return_value=fake):
            self.assertFalse(controls.is_paused())
            controls.set_paused(True)
            self.assertTrue(controls.is_paused())
            controls.set_paused(False)
            self.assertFalse(controls.is_paused())

    def test_pause_gate_blocks_requeue(self):
        from tasks import controls
        from tasks.notifications_tasks import requeue_notification

        fake = FakeRedis()
        fake.store[controls.PAUSE_KEY] = "1"
        row = Notification.objects.create(
            user=self.host, event="new_review", title="t", body="b"
        )
        with mock.patch("core.redis_util.get_redis", return_value=fake):
            with mock.patch("tasks.notifications_tasks.send_notification") as task:
                self.assertFalse(requeue_notification(row))
        task.assert_not_called()


class NotificationApiTests(APITestBase):
    SETTINGS = "/api/v1/notifications/settings/"

    def test_string_false_disables_and_bad_payload_changes_nothing(self):
        self.authenticate(self.host)
        off = self.client.patch(self.SETTINGS, {"new_poll": "false"})
        self.assertFalse(off.json()["events"]["new_poll"])
        bad = self.client.patch(self.SETTINGS, {"announcement": False, "bogus": True})
        self.assertEqual(bad.status_code, 400)
        self.assertTrue(self.client.get(self.SETTINGS).json()["events"]["announcement"])

    def test_subscription_endpoint_must_be_a_public_https_host(self):
        self.authenticate(self.host)
        keys = {"p256dh": "k", "auth": "a"}
        for endpoint in (
            "http://push.example.com/1", "https://127.0.0.1/x", "https://localhost/x",
            "https://valkey/x", "https://[::1]/x", "https://db.internal/x", "https://push.example.com:6379/x",
        ):
            with self.subTest(endpoint=endpoint):
                response = self.client.post(
                    "/api/v1/notifications/subscriptions/", {"endpoint": endpoint, "keys": keys}
                )
                self.assertEqual(response.status_code, 400)
        good = self.client.post("/api/v1/notifications/subscriptions/", {"endpoint": ENDPOINT, "keys": keys})
        self.assertEqual(good.status_code, 201)
        malformed = self.client.post(
            "/api/v1/notifications/subscriptions/", {"endpoint": ENDPOINT, "keys": "nope"}
        )
        self.assertEqual(malformed.status_code, 400)
