"""Shared test helpers: an authenticated APITestCase base + factories.

Run: uv run python manage.py test --settings=core.settings_test
"""

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from treks.models import Trek, TrekMember
from treks.services import create_trek

User = get_user_model()

DEFAULT_PASSWORD = "TestPass!1234"


def make_user(email: str = "participant@example.com", password: str = DEFAULT_PASSWORD, **extra) -> User:
    return User.objects.create_user(email=email, password=password, **extra)


class APITestBase(APITestCase):
    """Base with a ready organizer + trek and an authenticate() helper."""

    @classmethod
    def setUpTestData(cls):
        cls.host = make_user("host@example.com")
        cls.participant = make_user("participant@example.com")
        cls.other = make_user("other@example.com")
        cls.trek = create_trek(
            cls.host,
            {
                "title": "Test Trek",
                "description": "A test trek",
                "location": "Himalayas",
                "difficulty": Trek.Difficulty.MODERATE,
                "status": Trek.Status.PLANNING,
                "is_listed": True,
            },
        )

    def authenticate(self, user):
        self.client.force_authenticate(user=user)

    @classmethod
    def add_member(cls, user, trek=None, role=TrekMember.Role.PARTICIPANT) -> TrekMember:
        return TrekMember.objects.create(trek=trek or cls.trek, user=user, role=role)


class FakeRedis:
    """In-memory Redis stand-in for throttle/queue tests (no server needed).

    Implements the tiny surface the app uses: get/set/delete/expire/incr,
    pipelines and hashes. Monkeypatch ``core.throttling.get_redis`` (or
    ``core.redis_util.get_redis``) to return one.
    """

    def __init__(self):
        self.store: dict = {}
        self.expires: dict = {}

    # -- basics ---------------------------------------------------------
    def get(self, key):
        return self.store.get(key)

    def set(self, key, value, ex=None, nx=False):
        if nx and key in self.store:
            return None
        self.store[key] = value
        return True

    def delete(self, *keys):
        return sum(1 for key in keys if self.store.pop(key, None) is not None)

    def exists(self, key):
        return int(key in self.store)

    def expire(self, key, seconds):
        if key in self.store:
            self.expires[key] = seconds
            return True
        return False

    def incr(self, key):
        self.store[key] = int(self.store.get(key, 0)) + 1
        return self.store[key]

    def ping(self):
        return True

    # -- lists and counters (uptime) --------------------------------------
    def lpush(self, key, *values):
        for value in values:
            self.store.setdefault(key, []).insert(0, value)
        return len(self.store[key])

    def lrange(self, key, start, stop):
        return self.store.get(key, [])[start : stop + 1]

    def ltrim(self, key, start, stop):
        if key in self.store:
            self.store[key] = self.store[key][start : stop + 1]
        return True

    def hincrby(self, key, field, amount=1):
        bucket = self.store.setdefault(key, {})
        bucket[field] = int(bucket.get(field, 0)) + amount
        return bucket[field]

    # -- hashes (executing tracker) --------------------------------------
    def hset(self, key, field=None, value=None, mapping=None):
        bucket = self.store.setdefault(key, {})
        if mapping:
            bucket.update(mapping)
        elif field is not None:
            bucket[field] = value
        return len(bucket)

    def hget(self, key, field):
        return self.store.get(key, {}).get(field)

    def hdel(self, key, *fields):
        bucket = self.store.get(key, {})
        removed = sum(1 for field in fields if bucket.pop(field, None) is not None)
        if not bucket:
            self.store.pop(key, None)
        return removed

    def hgetall(self, key):
        return dict(self.store.get(key, {}))

    # -- pipelines --------------------------------------------------------
    def pipeline(self, transaction=False):
        parent = self
        commands = []

        class _Pipe:
            def __getattr__(self, name):
                def recorder(*args, **kwargs):
                    commands.append((name, args, kwargs))
                    return self

                return recorder

            def execute(self):
                results = []
                for name, args, kwargs in commands:
                    results.append(getattr(parent, name)(*args, **kwargs))
                return results

        return _Pipe()
