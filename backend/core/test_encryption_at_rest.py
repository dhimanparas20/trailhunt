"""Sensitive columns hold ciphertext; ``encrypt_rows`` can run twice and go back."""

from django.apps import apps
from django.db import connection
from django.test import TestCase
from django.utils import timezone

from connections.models import ChatMessage, Connection
from core.crypto import decrypt_text, lookup_hash
from core.encrypt_columns import BATCH, decrypt_rows, encrypt_existing, encrypt_rows
from core.fields import EncryptedTextField
from core.models import Feedback
from core.test_helpers import make_user
from interactions.models import DirectMessage
from notifications.models import Notification, PushSubscription, VapidKey
from panel.models import BlockedAddress
from treks.models import JoinRequest, TrekInquiry, TrekMember
from treks.services import create_trek
from users.models import ProfileLink, User

# The columns AGENTS.md promises are encrypted. Taking one off this list means
# storing it in the clear, so change it only together with that document.
ENCRYPTED = {
    "users.User": {"email"},
    "users.UserProfile": {
        "phone",
        "emergency_contact",
        "date_of_birth",
        "allergies",
        "medications",
        "medical_notes",
        "blood_group",
    },
    "users.ProfileLink": {"value"},
    "core.Feedback": {"email"},
    "panel.BlockedAddress": {"address"},
    "treks.TrekMember": {"leave_reason"},
    "treks.JoinRequest": {"message"},
    "treks.TrekInquiry": {"body", "host_reply"},
    "interactions.DirectMessage": {"body"},
    "connections.Connection": {"message"},
    "connections.ChatMessage": {"body"},
    "notifications.Notification": {"body"},
    "notifications.PushSubscription": {"p256dh", "auth_key"},
    "notifications.VapidKey": {"private_key"},
}


def raw(table: str, column: str, pk: int) -> str:
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT {column} FROM {table} WHERE id = %s", [pk])  # noqa: S608 — test names
        return cursor.fetchone()[0]


def set_raw(table: str, column: str, pk: int, value: str) -> None:
    with connection.cursor() as cursor:
        cursor.execute(f"UPDATE {table} SET {column} = %s WHERE id = %s", [value, pk])  # noqa: S608


class EncryptedColumnTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        user = make_user("plain.person@example.com")
        other = make_user("second.person@example.com")
        trek = create_trek(user, {"title": "Vault walk", "location": "Goa"})
        profile = user.profile
        for field in ENCRYPTED["users.UserProfile"]:
            setattr(profile, field, f"PLAIN {field}")
        profile.save()
        cls.rows = [
            (user, {"email": "plain.person@example.com"}),
            (profile, {field: f"PLAIN {field}" for field in ENCRYPTED["users.UserProfile"]}),
        ]

        def add(model, texts, **others):
            cls.rows.append((model.objects.create(**others, **texts), texts))

        add(ProfileLink, {"value": "PLAIN +91 99999 00000"}, user=user, kind="PHONE")
        add(Feedback, {"email": "PLAIN@example.com"}, name="n", subject="s", content="c")
        add(BlockedAddress, {"address": "PLAIN 203.0.113.9"}, address_hash="h", until=timezone.now())
        add(TrekMember, {"leave_reason": "PLAIN knee surgery"}, trek=trek, user=other, role="LEFT")
        add(JoinRequest, {"message": "PLAIN hello host"}, trek=trek, user=other)
        add(TrekInquiry, {"body": "PLAIN question", "host_reply": "PLAIN answer"}, trek=trek, sender=other)
        add(DirectMessage, {"body": "PLAIN trip message"}, trek=trek, sender=other, recipient=user)
        add(Connection, {"message": "PLAIN hi"}, requester=other, receiver=user, requested_at=timezone.now())
        add(ChatMessage, {"body": "PLAIN private chat"}, sender=other, recipient=user)
        add(Notification, {"body": "PLAIN push body"}, user=user, event="announcement", title="t", url="/")
        add(
            PushSubscription,
            {"p256dh": "PLAIN p256dh", "auth_key": "PLAIN auth"},
            user=user,
            endpoint="https://push.example.com/1",
        )
        add(VapidKey, {"private_key": "PLAIN private key"}, public_key="pub")

    def test_the_set_of_encrypted_fields_is_the_documented_one(self):
        found = {}
        for model in apps.get_models():
            names = {f.name for f in model._meta.local_fields if isinstance(f, EncryptedTextField)}
            if names:
                found[model._meta.label] = names
        self.assertEqual(found, ENCRYPTED)

    def test_every_one_is_ciphertext_in_the_database_and_plain_in_python(self):
        covered = {}
        for instance, texts in self.rows:
            meta = type(instance)._meta
            for field, plaintext in texts.items():
                with self.subTest(column=f"{meta.label}.{field}"):
                    stored = raw(meta.db_table, meta.get_field(field).column, instance.pk)
                    self.assertNotIn(plaintext, stored)
                    self.assertNotIn("PLAIN", stored)
                    self.assertTrue(stored.startswith("gAAAAA"), "not a Fernet token")
                    self.assertEqual(decrypt_text(stored), plaintext)
                    self.assertEqual(getattr(type(instance).objects.get(pk=instance.pk), field), plaintext)
            covered.setdefault(meta.label, set()).update(texts)
        self.assertEqual(covered, ENCRYPTED)

    def test_queryset_update_encrypts_too(self):
        link = ProfileLink.objects.get()
        ProfileLink.objects.filter(pk=link.pk).update(value="PLAIN new number")
        self.assertNotIn("PLAIN", raw("users_profilelink", "value", link.pk))

    def test_email_is_looked_up_and_unique_by_keyed_hash(self):
        user = make_user("  Mixed.Case@Example.com ")
        stored_hash = raw("users_user", "email_hash", user.pk)
        self.assertEqual(stored_hash, lookup_hash("mixed.case@example.com"))
        self.assertNotIn("@", stored_hash)
        self.assertEqual(User.objects.get_by_natural_key("MIXED.CASE@example.com"), user)
        from django.db import IntegrityError, transaction

        with self.assertRaises(IntegrityError), transaction.atomic():
            make_user("mixed.case@EXAMPLE.com")


class EncryptRowsTests(TestCase):
    TABLE, COLUMN = "core_feedback", "email"

    def plant(self, value: str) -> int:
        """A row as it looked before the column was encrypted."""
        row = Feedback.objects.create(name="n", subject="s", content="c")
        set_raw(self.TABLE, self.COLUMN, row.pk, value)
        return row.pk

    def stored(self, pk: int) -> str:
        return raw(self.TABLE, self.COLUMN, pk)

    def test_encrypt_is_idempotent_and_reversible(self):
        values = ["a@example.com", "नमस्ते 🏔", "gAAAAA looks like a token but is not", ""]
        ids = [self.plant(value) for value in values]
        encrypt_rows(connection, self.TABLE, self.COLUMN)
        once = [self.stored(pk) for pk in ids]
        for value, cipher in zip(values, once, strict=True):
            if value:
                self.assertNotEqual(cipher, value)
                self.assertEqual(decrypt_text(cipher), value)
            else:
                self.assertEqual(cipher, "")

        encrypt_rows(connection, self.TABLE, self.COLUMN)
        self.assertEqual([self.stored(pk) for pk in ids], once, "a second run encrypted again")

        decrypt_rows(connection, self.TABLE, self.COLUMN)
        self.assertEqual([self.stored(pk) for pk in ids], values)
        decrypt_rows(connection, self.TABLE, self.COLUMN)
        self.assertEqual([self.stored(pk) for pk in ids], values)

    def test_a_half_done_table_is_finished(self):
        done = Feedback.objects.create(name="n", subject="s", content="c", email="done@example.com")
        before = self.stored(done.pk)
        todo = self.plant("todo@example.com")
        encrypt_rows(connection, self.TABLE, self.COLUMN)
        self.assertEqual(self.stored(done.pk), before)
        self.assertEqual(decrypt_text(self.stored(todo)), "todo@example.com")

    def test_every_batch_is_processed(self):
        Feedback.objects.bulk_create(Feedback(name="n", subject="s", content="c") for _ in range(BATCH * 2 + 3))
        with connection.cursor() as cursor:
            cursor.execute("UPDATE core_feedback SET email = 'old@example.com'")
        encrypt_rows(connection, self.TABLE, self.COLUMN)
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM core_feedback WHERE email NOT LIKE 'gAAAAA%%'")
            self.assertEqual(cursor.fetchone()[0], 0)

    def test_migration_operation_runs_forwards_and_backwards(self):
        pk = self.plant("mig@example.com")
        operation = encrypt_existing("core", "Feedback", "email")
        editor = type("Editor", (), {"connection": connection})()
        operation.code(apps, editor)
        self.assertEqual(decrypt_text(self.stored(pk)), "mig@example.com")
        operation.reverse_code(apps, editor)
        self.assertEqual(self.stored(pk), "mig@example.com")
