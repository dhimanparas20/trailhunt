"""Isolated test settings (in60z pattern).

Run: cd backend && uv run python manage.py test --settings=core.settings_test

SQLite in-memory + locmem cache, throttles effectively off, no external
services. Never imports real ``backend/.env`` values that would break.
"""

from .settings import *  # noqa: F401,F403

DEBUG = True
SECRET_KEY = "test-secret-key-not-for-production"
ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]

# Django's test runner forces DEBUG=False, so tests get explicit keys
# (also exercises the real key path instead of the dev fallback).
import base64  # noqa: E402
import hashlib  # noqa: E402
import os  # noqa: E402

DATA_ENCRYPTION_KEY = base64.urlsafe_b64encode(hashlib.sha256(b"trailhunt-test-fernet").digest()).decode()
EMAIL_HASH_KEY = "trailhunt-test-hmac-key"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

# CI also runs the suite on Postgres, which production uses.
if os.getenv("TEST_DB") == "postgres":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.getenv("POSTGRES_DB", "trailhunt"),
            "USER": os.getenv("POSTGRES_USER", "trailhunt"),
            "PASSWORD": os.getenv("POSTGRES_PASSWORD", ""),
            "HOST": os.getenv("POSTGRES_HOST", "127.0.0.1"),
            "PORT": os.getenv("POSTGRES_PORT", "5432"),
        }
    }

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
    }
}

# Fast password hashing in tests.
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# Throttles off (the DB throttle is still exercised by dedicated tests).
REST_FRAMEWORK = {
    **REST_FRAMEWORK,  # noqa: F405 (star import from core.settings)
    "DEFAULT_THROTTLE_CLASSES": (),
    "DEFAULT_THROTTLE_RATES": {
        "anon": "999999/min",
        "user": "999999/min",
        "register": "999999/hour",
        "auth": "999999/min",
        "write": "999999/min",
        "join": "999999/hour",
        "join_check": "999999/hour",
        "upload": "999999/min",
        "code_send": "999999/hour",
        "code_check": "999999/hour",
        "visit": "999999/min",
    },
}

# No DB writes from the request logger in tests.
DRF_API_LOGGER_DATABASE = False

# Web push worker threads hold DB connections past test teardown
# (they outlive the test runner's destroy_test_db). Tests don't need
# real delivery — call paths still execute, just without the fan-out.
WEBPUSH_DISABLE = True

PUSH_SERVICE_HOSTS = ["push.example.com"]
# Failed logins would be counted in the shared store and leak between tests.
LOGIN_GUARD = False
# Same for the panel's visit and request counters.
PANEL_COUNTERS = False

# Tests never call GitHub, whatever backend/.env says.
GITHUB_TOKEN = ""

# Email is off unless a test turns it on, so nothing is queued or sent by the
# rest of the suite, whatever backend/.env holds.
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
EMAIL_ENABLED = False
EMAIL_HOST_USER = "tests@example.com"
EMAIL_HOST_PASSWORD = "not-a-real-password"
DEFAULT_FROM_EMAIL = "TrailHunt <tests@example.com>"
ADMIN_ALERT_EMAIL = []
TRIP_REMINDER_DAYS = 3

LOGGING = {
    "version": 1,
    "disable_existing_loggers": True,
    "handlers": {},
    "root": {"handlers": [], "level": "CRITICAL"},
}
