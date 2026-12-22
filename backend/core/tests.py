"""Core tests: ping, pagination envelope, Redis throttling."""

from unittest import mock

from django.test import override_settings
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
                request = factory.get("/api/v1/treks/public/")
                request.user = type("Anon", (), {"is_authenticated": False})()
                allowed.append(throttle.allow_request(request, View))
        self.assertEqual(allowed, [True, True, True, False, False])
        self.assertTrue(any(key.startswith("throttle:anon:") for key in fake.store))

    def test_keys_hash_identifier_no_pii(self):
        fake = FakeRedis()
        factory = APIRequestFactory()

        class View:
            throttle_scope = "anon"

        request = factory.get("/", REMOTE_ADDR="203.0.113.9")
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
        request = factory.get("/")
        request.user = type("Anon", (), {"is_authenticated": False})()
        with mock.patch("core.throttling.get_redis", side_effect=boom):
            self.assertTrue(throttle.allow_request(request, View))
