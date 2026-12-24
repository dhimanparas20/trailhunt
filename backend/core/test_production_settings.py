"""Production must not come up without its secrets.

Each case starts a fresh interpreter, because settings are read once. Every
variable is set explicitly (empty = missing) so a local ``backend/.env``
cannot fill the gaps.
"""

import os
import subprocess
import sys
from pathlib import Path

from cryptography.fernet import Fernet
from django.test import SimpleTestCase

BACKEND = Path(__file__).resolve().parent.parent

PRODUCTION = {
    "DJANGO_SETTINGS_MODULE": "core.settings",
    "PROD_ENV": "true",
    "DJANGO_DEBUG": "false",
    "DJANGO_SECRET_KEY": "k" * 60,
    "DJANGO_ALLOWED_HOSTS": "api.example.com",
    "DATA_ENCRYPTION_KEY": Fernet.generate_key().decode(),
    "EMAIL_HASH_KEY": "h" * 40,
    "DJANGO_USE_S3": "false",
    "DJANGO_USE_EXTERNAL_DB": "false",
}

REPORT = """
import django
django.setup()
from django.conf import settings as s
print(s.DEBUG, s.SESSION_COOKIE_SECURE, s.CSRF_COOKIE_SECURE, s.SECURE_HSTS_SECONDS > 0, s.CORS_ALLOW_ALL_ORIGINS)
"""


class ProductionSettingsTests(SimpleTestCase):
    def start(self, **changes):
        env = {**os.environ, **PRODUCTION, "CORS_ALLOW_ALL_ORIGINS": "", **changes}
        return subprocess.run(  # noqa: S603 — our own interpreter and code
            [sys.executable, "-c", REPORT], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=60
        )

    def assert_refuses(self, message: str, **changes):
        result = self.start(**changes)
        self.assertNotEqual(result.returncode, 0, f"started anyway with {changes}")
        self.assertIn(message, result.stderr)

    def test_complete_configuration_starts_hardened(self):
        result = self.start()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.split()[-5:], ["False", "True", "True", "True", "False"])

    def test_refuses_debug_in_production(self):
        self.assert_refuses("DJANGO_DEBUG must be false", DJANGO_DEBUG="true")

    def test_refuses_without_secret_key(self):
        self.assert_refuses("DJANGO_SECRET_KEY", DJANGO_SECRET_KEY="")

    def test_refuses_without_allowed_hosts(self):
        self.assert_refuses("DJANGO_ALLOWED_HOSTS", DJANGO_ALLOWED_HOSTS="")

    def test_refuses_without_encryption_key(self):
        self.assert_refuses("DATA_ENCRYPTION_KEY", DATA_ENCRYPTION_KEY="")

    def test_refuses_without_email_hash_key(self):
        self.assert_refuses("EMAIL_HASH_KEY", EMAIL_HASH_KEY="")
