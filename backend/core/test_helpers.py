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
