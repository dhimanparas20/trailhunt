"""Queue pause gate, job status/revoke helpers, and the executing tracker.

Huey runs on its in-memory storage and Redis is ``FakeRedis``: no server.
"""

import json
from unittest import mock

from django.test import TestCase
from huey.storage import MemoryStorage

from core.test_helpers import FakeRedis, make_user
from notifications.models import Notification
from tasks import controls, executing
from tasks.huey_app import huey
from tasks.notifications_tasks import requeue_notification, send_notification
from tasks.tasks import get_task_status, list_active_jobs, stop_task


class QueueTestCase(TestCase):
    def setUp(self):
        self.redis = FakeRedis()
        for target in ("core.redis_util.get_redis", "tasks.executing.get_redis"):
            patcher = mock.patch(target, return_value=self.redis)
            patcher.start()
            self.addCleanup(patcher.stop)
        for name, value in (("storage", MemoryStorage(huey.name)), ("_immediate", False)):
            patcher = mock.patch.object(huey, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        # The real one would close the test's own connection.
        patcher = mock.patch("tasks.executing.close_old_connections")
        self.reconnect = patcher.start()
        self.addCleanup(patcher.stop)


class PauseGateTests(QueueTestCase):
    def test_pause_and_resume(self):
        self.assertFalse(controls.is_paused())
        self.assertTrue(controls.set_paused(True))
        self.assertTrue(controls.is_paused())
        self.assertFalse(controls.set_paused(False))
        self.assertFalse(controls.is_paused())

    def test_store_down_never_raises_and_counts_as_running(self):
        with mock.patch("core.redis_util.get_redis", side_effect=ConnectionError):
            with self.assertLogs("tasks.controls", "WARNING"):
                self.assertFalse(controls.is_paused())
                self.assertFalse(controls.set_paused(True))

    def test_paused_queue_takes_no_new_jobs(self):
        row = Notification.objects.create(user=make_user("q@example.com"), event="announcement", title="t", url="/")
        controls.set_paused(True)
        self.assertFalse(requeue_notification(row))
        self.assertEqual(huey.pending(), [])
        controls.set_paused(False)
        self.assertTrue(requeue_notification(row))
        row.refresh_from_db()
        self.assertEqual([task.id for task in huey.pending()], [row.task_id])


class StatusAndStopTests(QueueTestCase):
    def test_unknown_id(self):
        self.assertEqual(get_task_status("nope")["status"], "not_found")

    def test_pending_then_revoked(self):
        task_id = send_notification(1).id
        self.assertEqual(get_task_status(task_id)["status"], "pending")
        outcome = stop_task(task_id, revoke_once=False)
        self.assertEqual((outcome["stopped"], outcome["status_before"]), (True, "pending"))
        jobs = list_active_jobs()
        self.assertTrue(jobs["ok"])
        self.assertEqual([(job["id"], job["revoked"], job["args"]) for job in jobs["pending"]], [(task_id, True, [1])])

    def test_scheduled(self):
        task_id = send_notification.schedule(args=(2,), delay=600).id
        # The consumer moves a delayed job from the queue to the schedule.
        huey.add_schedule(huey.dequeue())
        self.assertEqual(get_task_status(task_id)["status"], "scheduled")
        self.assertEqual(list_active_jobs()["scheduled_count"], 1)
        self.assertIn("skip", stop_task(task_id)["note"])

    def test_finished_job_is_left_alone(self):
        task = send_notification(999999)
        huey.execute(huey.dequeue())
        self.assertEqual(get_task_status(task.id)["status"], "complete")
        self.assertEqual(self.reconnect.call_count, 2)  # before and after every job
        outcome = stop_task(task.id)
        self.assertEqual((outcome["stopped"], outcome["revoked"]), (False, False))

    def test_failed_job(self):
        task = send_notification(1)
        with mock.patch("notifications.models.Notification.objects.filter", side_effect=RuntimeError("boom")):
            with self.assertLogs("huey", "ERROR"):
                huey.execute(huey.dequeue())
        status = get_task_status(task.id)
        self.assertEqual(status["status"], "failed")
        self.assertIn("boom", str(status["result"]))

    def test_broken_store_is_reported_not_raised(self):
        with mock.patch.object(huey, "pending", side_effect=ConnectionError("down")):
            jobs = list_active_jobs()
        self.assertFalse(jobs["ok"])
        self.assertEqual(jobs["errors"], ["pending: down"])


class ExecutingTrackerTests(QueueTestCase):
    def task(self, task_id="abc"):
        return mock.Mock(id=task_id, args=(1, object()), kwargs={"k": 1}, retries=0)

    def test_tracked_while_running_then_cleared(self):
        executing.mark_started(self.task())
        self.assertEqual(get_task_status("abc")["status"], "executing")
        self.assertEqual(list_active_jobs()["executing_count"], 1)
        self.assertIn("already executing", stop_task("abc")["note"])
        executing.mark_finished(self.task())
        self.assertEqual(executing.list_executing(), [])

    def test_crash_leftovers_and_garbage_are_pruned(self):
        old = json.dumps({"id": "old", "started_at": "2020-01-01T00:00:00+00:00"})
        for key, value in (("old", old), ("junk", "{not json"), ("bare", "{}")):
            self.redis.hset(executing.REDIS_HASH_KEY, key, value)
        self.assertEqual(executing.list_executing(), [])
        self.assertEqual(self.redis.hgetall(executing.REDIS_HASH_KEY), {})

    def test_tracking_failure_never_breaks_a_job(self):
        with mock.patch("tasks.executing.get_redis", side_effect=ConnectionError):
            with self.assertLogs("tasks.executing", "WARNING"):
                executing.mark_started(self.task())
                executing.mark_finished(self.task())
                self.assertIsNone(executing.get_executing("abc"))
