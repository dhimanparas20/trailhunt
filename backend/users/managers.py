"""Custom user manager: email is the login identifier.

Emails are stored encrypted (``User.email``) with a keyed ``email_hash``
column for uniqueness and lookups, so all natural-key operations go through
``core.crypto.lookup_hash`` — never through the encrypted column.
"""

from django.contrib.auth.base_user import BaseUserManager

from core.crypto import lookup_hash


class UserManager(BaseUserManager):
    """Manager for the email-based User (no username)."""

    use_in_migrations = True

    def _create_user(self, email: str, password: str | None, **extra_fields):
        if not email:
            raise ValueError("An email address is required")
        email = self.normalize_email(email).strip().lower()
        user = self.model(email=email, **extra_fields)
        user.set_password(password)  # None → unusable password
        user.save(using=self._db)
        return user

    def create_user(self, email: str, password: str | None = None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email: str, password: str, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        if extra_fields.get("is_staff") is not True or extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_staff=True and is_superuser=True")
        return self._create_user(email, password, **extra_fields)

    def get_by_natural_key(self, email: str):
        """Login/natural-key lookup via the keyed hash column."""
        return self.get(email_hash=lookup_hash(email))
