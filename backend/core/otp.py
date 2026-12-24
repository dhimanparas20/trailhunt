"""One-time codes for password reset and email verification.

Codes live only in Valkey, hashed, with a short life and a capped number of
guesses. ``ident`` is the account's ``email_hash``, so no address is stored.
Unlike the throttles this fails closed: without the store there is no code.
"""

import functools
import secrets
import time

from django.utils.crypto import constant_time_compare, salted_hmac
from rest_framework import exceptions

from core.redis_util import get_redis

RESET = "reset"
VERIFY = "verify"

TTL_SECONDS = 600
MAX_ATTEMPTS = 5
COOLDOWN_SECONDS = 60
MAX_SENDS_PER_HOUR = 5


class Unavailable(exceptions.APIException):
    status_code = 503
    public_message = True
    default_detail = "Codes cannot be sent right now. Try again shortly."


def _fail_closed(func):
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except exceptions.APIException:
            raise
        except Exception as exc:
            raise Unavailable() from exc

    return wrapper


def _key(purpose: str, ident: str, part: str) -> str:
    return f"otp:{purpose}:{ident}:{part}"


def _digest(purpose: str, ident: str, code: str) -> str:
    return salted_hmac("trailhunt.otp", f"{purpose}|{ident}|{code}", algorithm="sha256").hexdigest()


@_fail_closed
def claim_send(purpose: str, ident: str) -> None:
    """Take a send slot (cooldown + hourly cap) or raise ``Throttled``."""
    store = get_redis()
    now = int(time.time())
    wait_key = _key(purpose, ident, "wait")
    if not store.set(wait_key, now + COOLDOWN_SECONDS, ex=COOLDOWN_SECONDS, nx=True):
        until = int(store.get(wait_key) or now + COOLDOWN_SECONDS)
        raise exceptions.Throttled(wait=max(until - now, 1))
    hour_key = _key(purpose, ident, f"hour:{now // 3600}")
    count = store.incr(hour_key)
    store.expire(hour_key, 3600)
    if count > MAX_SENDS_PER_HOUR:
        raise exceptions.Throttled(wait=3600 - now % 3600)


@_fail_closed
def issue(purpose: str, ident: str) -> str:
    """A fresh code; any earlier one for this purpose stops working."""
    code = f"{secrets.randbelow(1_000_000):06d}"
    store = get_redis()
    store.delete(_key(purpose, ident, "tries"))
    store.set(_key(purpose, ident, "code"), _digest(purpose, ident, code), ex=TTL_SECONDS)
    return code


@_fail_closed
def check(purpose: str, ident: str, code: str) -> bool:
    """True for the right code. Every call spends one of the attempts."""
    store = get_redis()
    stored = store.get(_key(purpose, ident, "code"))
    if not stored:
        return False
    tries_key = _key(purpose, ident, "tries")
    tries = store.incr(tries_key)
    store.expire(tries_key, TTL_SECONDS)
    if tries > MAX_ATTEMPTS:
        store.delete(_key(purpose, ident, "code"))
        return False
    return constant_time_compare(stored, _digest(purpose, ident, code))


@_fail_closed
def consume(purpose: str, ident: str) -> bool:
    """Burn the code; False when somebody else already did."""
    return bool(get_redis().delete(_key(purpose, ident, "code")))
