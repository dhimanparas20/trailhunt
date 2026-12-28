"""Slow down password guessing, per account and per address.

The request throttles count requests from one address; these count failed logins
for one account, so spreading guesses over many addresses does not help. Keys are
hashed. Fails open: without the store the password check still stands.
"""

import hashlib
import logging

from django.conf import settings
from django.contrib import admin
from django.shortcuts import render

from core.crypto import lookup_hash
from core.redis_util import get_redis
from core.throttling import client_ip

logger = logging.getLogger(__name__)

WINDOW_SECONDS = 15 * 60
# The lower limit is per account and address, so a stranger's wrong guesses do
# not quickly lock the owner out.
MAX_PER_ADDRESS = 10
MAX_PER_ACCOUNT = 50


def _keys(request, email: str) -> dict[str, int]:
    account = lookup_hash(str(email).strip().lower())
    pair = hashlib.sha256(f"{account}|{client_ip(request)}".encode()).hexdigest()[:32]
    return {f"login:pair:{pair}": MAX_PER_ADDRESS, f"login:account:{account[:32]}": MAX_PER_ACCOUNT}


def is_blocked(request, email: str) -> bool:
    if not (settings.LOGIN_GUARD and email):
        return False
    keys = _keys(request, email)
    try:
        counts = get_redis().mget(list(keys))
    except Exception:  # noqa: BLE001
        logger.warning("Login guard store unavailable")
        return False
    return any(int(count or 0) >= limit for count, limit in zip(counts, keys.values(), strict=True))


def failed(request, email: str) -> None:
    from panel.site import note_refused

    note_refused(client_ip(request), "login")
    if not (settings.LOGIN_GUARD and email):
        return
    try:
        pipe = get_redis().pipeline(transaction=False)
        for key in _keys(request, email):
            pipe.incr(key)
            pipe.expire(key, WINDOW_SECONDS)
        pipe.execute()
    except Exception:  # noqa: BLE001
        logger.warning("Login guard store unavailable")


def succeeded(request, email: str) -> None:
    if not (settings.LOGIN_GUARD and email):
        return
    try:
        get_redis().delete(*_keys(request, email))
    except Exception:  # noqa: BLE001
        logger.warning("Login guard store unavailable")


def admin_login(request):
    """The admin login page behind the same limits."""
    if request.method != "POST":
        return admin.site.login(request)
    email = request.POST.get("username", "")
    if is_blocked(request, email):
        return render(request, "admin/login_blocked.html", {"minutes": WINDOW_SECONDS // 60}, status=429)
    response = admin.site.login(request)
    if response.status_code == 302 and request.user.is_authenticated:
        succeeded(request, email)
    else:
        failed(request, email)
    return response
