"""Core tests: ping, pagination envelope, Redis throttling."""

from unittest import mock

from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIRequestFactory

from core.throttling import RedisScopedRateThrottle, parse_rate

from .test_helpers import APITestBase, FakeRedis


class PingTests(APITestBase):
    def test_ping_returns_pong(self):
        response = self.client.get("/ping/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "pong")
        self.assertTrue(response.json()["db"])


class PaginationEnvelopeTests(APITestBase):
    def test_list_uses_standard_envelope(self):
        self.authenticate(self.host)
        response = self.client.get("/api/v1/treks/")
        self.assertEqual(response.status_code, 200)
        for key in ("items", "page", "page_size", "total", "pages", "next", "previous"):
            self.assertIn(key, response.json())


class ThrottleTests(APITestBase):
    """The Redis throttle store (FakeRedis; no server needed)."""

    def test_parse_rate(self):
        self.assertEqual(parse_rate("10/hour"), (10, 3600))
        self.assertEqual(parse_rate("60/min"), (60, 60))
        with self.assertRaises(ValueError):
            parse_rate("bogus")

    @override_settings(
        REST_FRAMEWORK={
            "DEFAULT_THROTTLE_RATES": {
                "anon": "3/min",
            }
        }
    )
    def test_blocks_after_limit(self):
        fake = FakeRedis()
        factory = APIRequestFactory()

        class View:
            throttle_scope = "anon"

        throttle = RedisScopedRateThrottle()
        throttle.scope = "anon"
        with mock.patch("core.throttling.get_redis", return_value=fake):
            allowed = []
            for _ in range(5):
                request = factory.post("/api/v1/treks/public/")
                request.user = type("Anon", (), {"is_authenticated": False})()
                allowed.append(throttle.allow_request(request, View))
        self.assertEqual(allowed, [True, True, True, False, False])
        self.assertTrue(any(key.startswith("throttle:anon:") for key in fake.store))

    def test_keys_hash_identifier_no_pii(self):
        fake = FakeRedis()
        factory = APIRequestFactory()

        class View:
            throttle_scope = "anon"

        request = factory.post("/", REMOTE_ADDR="203.0.113.9")
        request.user = type("Anon", (), {"is_authenticated": False})()
        throttle = RedisScopedRateThrottle()
        throttle.scope = "anon"
        with mock.patch("core.throttling.get_redis", return_value=fake):
            self.assertTrue(throttle.allow_request(request, View))
        keys = " ".join(fake.store)
        self.assertIn("throttle:anon:", keys)
        self.assertNotIn("203.0.113.9", keys)  # identifiers are hashed, never raw

    def test_fails_open_when_store_down(self):
        def boom():
            raise ConnectionError("store down")

        factory = APIRequestFactory()

        class View:
            throttle_scope = "anon"

        throttle = RedisScopedRateThrottle()
        throttle.scope = "anon"
        request = factory.post("/")
        request.user = type("Anon", (), {"is_authenticated": False})()
        with mock.patch("core.throttling.get_redis", side_effect=boom):
            self.assertTrue(throttle.allow_request(request, View))


class ScopedThrottleTests(APITestBase):
    """Each view must get its own scope's rate, not the ``anon`` fallback."""

    def _with_rates(self, **rates):
        from django.conf import settings

        merged = {**settings.REST_FRAMEWORK, "DEFAULT_THROTTLE_RATES": {
            **settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"], **rates,
        }}
        fake = FakeRedis()
        self.enterContext(override_settings(REST_FRAMEWORK=merged))
        self.enterContext(mock.patch("core.throttling.get_redis", return_value=fake))

    def test_scopes_apply_to_their_endpoints(self):
        self._with_rates(register="2/hour", auth="2/min", join="2/hour", write="2/min")
        self.assertEqual(self._codes("/api/v1/auth/register/"), [400, 400, 429])
        self.assertEqual(self._codes("/api/token/"), [400, 400, 429])
        self.authenticate(self.other)
        self.assertEqual(self._codes("/api/v1/users/me/password/"), [400, 400, 429])
        self.assertEqual(self._codes("/api/v1/join/ZZZZZZZZ/"), [404, 404, 429])
        self.assertEqual(self._codes("/api/v1/notifications/subscriptions/"), [400, 400, 429])

    def test_reads_do_not_spend_the_write_budget(self):
        self._with_rates(join="1/hour")
        self.authenticate(self.other)
        codes = [self.client.get("/api/v1/join-requests/").status_code for _ in range(3)]
        self.assertEqual(codes, [200, 200, 200])

    def _codes(self, url):
        return [self.client.post(url, {}).status_code for _ in range(3)]


class AccessLogFilterTests(APITestBase):
    def test_filter_reads_real_gunicorn_lines(self):
        import logging

        from core.logging_filters import QuietAccessFilter

        def kept(line, status):
            message = f'10.0.0.1 - - [22/Dec/2026:10:00:00 +0530] "{line} HTTP/1.1" {status} 20 "-" "curl"'
            return QuietAccessFilter().filter(
                logging.LogRecord("gunicorn.access", logging.INFO, "", 0, message, (), None)
            )

        self.assertFalse(kept("GET /ping/", 200))
        self.assertTrue(kept("GET /ping/", 503))
        self.assertTrue(kept("POST /api/token/", 200))


class ApiLoggerMaskingTests(APITestBase):
    def test_personal_data_is_masked_before_it_is_stored(self):
        from drf_api_logger.utils import mask_sensitive_data

        payload = {"email": "a@b.c", "profile": {"phone": "98100", "allergies": "nuts"}, "body": "private"}
        stored = str(mask_sensitive_data(payload))
        for secret in ("a@b.c", "98100", "nuts", "private"):
            self.assertNotIn(secret, stored)


class AdminDashboardTests(APITestBase):
    """The super admin pages keep a fixed query budget as data grows."""

    def setUp(self):
        super().setUp()
        self.host.is_staff = self.host.is_superuser = True
        self.host.save(update_fields=["is_staff", "is_superuser"])
        self.client.force_login(self.host)

    def _notify(self, count: int, **kwargs):
        from notifications.models import Notification

        for index in range(count):
            Notification.objects.create(user=self.participant, event="poll", title=f"N{index}", **kwargs)

    def _query_count(self, url: str) -> int:
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return len(queries)

    def test_jobs_snapshot_counts_and_query_budget(self):
        from notifications.models import Notification

        self._notify(3, status=Notification.Status.SENT, sent_at=timezone.now())
        self._notify(1, status=Notification.Status.FAILED)
        stats = self.client.get("/admin/tasks/?json=1").json()["notifications"]
        self.assertEqual((stats["sent"], stats["failed"], stats["sent_24h"]), (3, 1, 3))
        self.assertEqual(stats["success_rate"], 75)

        before = self._query_count("/admin/tasks/?json=1")
        self._notify(10)
        self.assertEqual(self._query_count("/admin/tasks/?json=1"), before)

    def test_analytics_top_hosts_and_query_budget(self):
        from core.analytics import _top_hosts
        from treks.models import Trek, TrekMember

        before = self._query_count("/admin/analytics/")
        baseline = {host.pk: (host.treks_hosted, host.members_hosted) for host in _top_hosts()}
        for index in range(3):
            trek = Trek.objects.create(
                created_by=self.host, title=f"T{index}", slug=f"budget-{index}", join_code=f"BUDGET{index}"
            )
            TrekMember.objects.create(trek=trek, user=self.host, role=TrekMember.Role.HOST)
            TrekMember.objects.create(trek=trek, user=self.participant, role=TrekMember.Role.PARTICIPANT)
        self.assertEqual(self._query_count("/admin/analytics/"), before)

        treks, people = baseline.get(self.host.pk, (0, 0))
        host = next(host for host in _top_hosts() if host.pk == self.host.pk)
        self.assertEqual((host.treks_hosted, host.members_hosted), (treks + 3, people + 6))
