"""Encryption keys, ciphertext handling and keyed lookup hashes."""

import base64

from cryptography.fernet import Fernet
from django.test import SimpleTestCase, override_settings

from core import crypto

KEY = Fernet.generate_key().decode()


class _FreshKey(SimpleTestCase):
    def setUp(self):
        # The cipher is cached per process; every test reads its own settings.
        crypto._fernet.cache_clear()
        self.addCleanup(crypto._fernet.cache_clear)


class EncryptDecryptTests(_FreshKey):
    def test_round_trip_is_not_deterministic(self):
        for value in ("a@example.com", "नमस्ते 🏔", "x" * 5000, " "):
            first, second = crypto.encrypt_text(value), crypto.encrypt_text(value)
            self.assertNotEqual(first, second)
            self.assertNotIn(value.strip() or "plaintext", first)
            self.assertEqual(crypto.decrypt_text(first), value)

    def test_empty_values_pass_through(self):
        for value in (None, ""):
            self.assertEqual(crypto.encrypt_text(value), value)
            self.assertEqual(crypto.decrypt_text(value), value)

    def test_bad_or_foreign_ciphertext_reads_as_empty_and_is_logged(self):
        foreign = Fernet(Fernet.generate_key()).encrypt(b"secret").decode()
        for token in ("plain text", "gAAAAAbroken", foreign, "नमस्ते"):
            with self.subTest(token=token), self.assertLogs("core.crypto", "ERROR") as logs:
                self.assertEqual(crypto.decrypt_text(token), "")
            self.assertNotIn(token, "\n".join(logs.output))


class KeyTests(_FreshKey):
    @override_settings(DATA_ENCRYPTION_KEY=KEY, DEBUG=False)
    def test_configured_key_is_the_one_used(self):
        self.assertEqual(Fernet(KEY.encode()).decrypt(crypto.encrypt_text("v").encode()), b"v")

    @override_settings(DATA_ENCRYPTION_KEY=KEY.rstrip("="), DEBUG=False)
    def test_key_without_padding_is_accepted(self):
        self.assertEqual(crypto._fernet_key(), KEY.encode())

    @override_settings(DEBUG=False)
    def test_production_refuses_a_missing_or_invalid_key(self):
        short = base64.urlsafe_b64encode(b"too short").decode()
        for bad in ("", short, "not base64 !!"):
            with self.subTest(key=bad), override_settings(DATA_ENCRYPTION_KEY=bad):
                with self.assertRaisesMessage(RuntimeError, "DATA_ENCRYPTION_KEY"):
                    crypto._fernet_key()

    @override_settings(DEBUG=False, EMAIL_HASH_KEY="")
    def test_production_refuses_a_missing_hash_key(self):
        with self.assertRaisesMessage(RuntimeError, "EMAIL_HASH_KEY"):
            crypto.lookup_hash("a@example.com")

    @override_settings(DEBUG=True, DATA_ENCRYPTION_KEY="", EMAIL_HASH_KEY="", SECRET_KEY="one")
    def test_dev_fallback_is_stable_and_follows_the_secret_key(self):
        with self.assertLogs("core.crypto", "WARNING"):
            first, hashed = crypto._fernet_key(), crypto.lookup_hash("a@example.com")
            self.assertEqual(crypto._fernet_key(), first)
            self.assertEqual(crypto.lookup_hash("a@example.com"), hashed)
            with override_settings(SECRET_KEY="two"):
                self.assertNotEqual(crypto._fernet_key(), first)
                self.assertNotEqual(crypto.lookup_hash("a@example.com"), hashed)


class LookupHashTests(SimpleTestCase):
    def test_normalised_keyed_and_bound_to_its_purpose(self):
        base = crypto.lookup_hash("a@example.com")
        self.assertEqual(len(base), 64)
        self.assertEqual(crypto.lookup_hash("  A@Example.COM "), base)
        self.assertNotEqual(crypto.lookup_hash("b@example.com"), base)
        self.assertNotEqual(crypto.lookup_hash("a@example.com", purpose="phone"), base)
        with override_settings(EMAIL_HASH_KEY="another"):
            self.assertNotEqual(crypto.lookup_hash("a@example.com"), base)
