"""Model fields that are encrypted at rest.

``EncryptedTextField`` stores plaintext in Python memory and ciphertext in
the database (Fernet, key from ``DATA_ENCRYPTION_KEY``). Attributes on
loaded instances are plain strings, so serializers and admin work on
plaintext; writes transparently encrypt.

Because Fernet tokens are non-deterministic, these columns cannot be
filtered, ordered or made unique — always pair them with a keyed hash
column (``core.crypto.lookup_hash``) for lookups/uniqueness.
"""

from django.db import models

from core import crypto


class EncryptedTextField(models.TextField):
    """Text stored encrypted at rest; plaintext in Python."""

    description = "Fernet-encrypted text (plaintext in memory, encrypted at rest)"

    def get_prep_value(self, value):
        if value is None or value == "":
            return value
        return crypto.encrypt_text(str(value))

    def from_db_value(self, value, expression, connection):  # noqa: ARG002 (DRF/ORM signature)
        if value is None or value == "":
            return value
        return crypto.decrypt_text(value)
