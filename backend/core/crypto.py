"""Key-based encryption and keyed lookup hashes for user PII.

Rules (BACKEND.md):
- Sensitive values (email, phone, emergency contact) are stored encrypted at
  rest with Fernet (symmetric, key from ``DATA_ENCRYPTION_KEY``).
- Unique/lookup columns store a keyed HMAC-SHA256 of the normalized value
  (``EMAIL_HASH_KEY``), never plaintext and never a raw unsalted digest.
- Fernet tokens are non-deterministic, so encrypted columns are never used
  for filtering or uniqueness; the ``*_hash`` columns are.
- Keys live only in ``backend/.env``. Outside DEBUG the app refuses to start
  without valid keys; inside DEBUG a deterministic dev fallback is derived
  from ``SECRET_KEY`` (dev data only) with a loud warning.
"""

import base64
import hashlib
import hmac
import logging
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

logger = logging.getLogger(__name__)

_DEV_KEY_WARNING = (
    "%s is missing or invalid; using a deterministic dev fallback derived from "
    "SECRET_KEY. Fine for local dev data, NOT valid for production."
)


def _fernet_key() -> bytes:
    """Return the url-safe base64-encoded Fernet key (validates via ``Fernet()``).

    Raises:
        RuntimeError: in production (DEBUG=false) when the configured key is
            missing or invalid.
    """
    from django.conf import settings

    raw = getattr(settings, "DATA_ENCRYPTION_KEY", "")
    if raw:
        # Fernet() takes the *encoded* key: pad and keep as ascii bytes.
        encoded = (raw + "=" * (-len(raw) % 4)).encode("ascii")
        try:
            Fernet(encoded)  # validates 32-byte length
            return encoded
        except Exception:
            logger.error(
                "DATA_ENCRYPTION_KEY is set but invalid; expected a Fernet key "
                '(python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")'
            )
    if not settings.DEBUG:
        raise RuntimeError("DATA_ENCRYPTION_KEY is required when DJANGO_DEBUG=false")
    logger.warning(_DEV_KEY_WARNING, "DATA_ENCRYPTION_KEY")
    digest = hashlib.sha256((settings.SECRET_KEY + "::trailhunt-dev-fernet").encode()).digest()
    return base64.urlsafe_b64encode(digest)


def _hmac_key() -> bytes:
    """Return the HMAC key for lookup hashes.

    Raises:
        RuntimeError: in production (DEBUG=false) when the key is missing.
    """
    from django.conf import settings

    raw = getattr(settings, "EMAIL_HASH_KEY", "")
    if raw:
        return raw.encode()
    if not settings.DEBUG:
        raise RuntimeError("EMAIL_HASH_KEY is required when DJANGO_DEBUG=false")
    logger.warning(_DEV_KEY_WARNING, "EMAIL_HASH_KEY")
    return hashlib.sha256((settings.SECRET_KEY + "::trailhunt-dev-hmac").encode()).digest()


@lru_cache(maxsize=1)
def _fernet() -> Fernet:
    return Fernet(_fernet_key())


def encrypt_text(value: str | None) -> str | None:
    """Encrypt a plaintext string into a Fernet token string (``None``/``""`` pass through)."""
    if value is None or value == "":
        return value
    return _fernet().encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_text(token: str | None) -> str | None:
    """Decrypt a Fernet token back to plaintext; un-decryptable values return ``""`` and log.

    Never raises: corrupt rows must not take down requests (logged as ERROR).
    """
    if token is None or token == "":
        return token
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, UnicodeError):
        logger.error("Undecryptable value found in an encrypted column (wrong key or corrupt data)")
        return ""


def lookup_hash(value: str, purpose: str = "email") -> str:
    """Keyed, purpose-bound SHA-256 hash for unique columns and lookups.

    The purpose is mixed into the message so a hash leaked from one column
    cannot be reused to match another (BACKEND.md 4.5: codes/hashes are
    purpose-bound).
    """
    message = f"{purpose}:{str(value).strip().lower()}".encode()
    return hmac.new(_hmac_key(), message, hashlib.sha256).hexdigest()
