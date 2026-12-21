"""Core tests: ping, pagination envelope, DB throttling."""

from django.test import override_settings
from rest_framework.test import APIRequestFactory

from core.models import RateLimitCounter
from core.throttling import DbScopedRateThrottle, parse_rate

from .test_helpers import APITestBase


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
    """The DB throttle store (no Redis in this project)."""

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
        factory = APIRequestFactory()

        class View:
            throttle_scope = "anon"

        throttle = DbScopedRateThrottle()
        throttle.scope = "anon"
        allowed = []
        for _ in range(5):
            request = factory.get("/api/v1/treks/public/")
            request.user = type("Anon", (), {"is_authenticated": False})()
            allowed.append(throttle.allow_request(request, View))
        self.assertEqual(allowed, [True, True, True, False, False])
        self.assertGreaterEqual(RateLimitCounter.objects.count(), 1)
        # Keys must not contain PII: they are scope + hash + window.
        counter = RateLimitCounter.objects.first()
        self.assertTrue(counter.key.startswith("anon:"))

    def test_keys_hash_identifier(self):
        factory = APIRequestFactory()

        class View:
            throttle_scope = "anon"

        request = factory.get("/", REMOTE_ADDR="203.0.113.9")
        request.user = type("Anon", (), {"is_authenticated": False})()
        throttle = DbScopedRateThrottle()
        throttle.scope = "anon"
        throttle.allow_request(request, View)
        counter = RateLimitCounter.objects.first()
        self.assertIn("anon:", counter.key)
        self.assertNotIn("203.0.113.9", counter.key)
