"""Counting visits.

A signed-in person's visits are linked to their account: an admin can follow what
they did, and the rows go with the account. Everyone else stays anonymous: a
visitor is a hash of address and browser, mixed with a random value that is
replaced every day and never written to the database. The same browser gets a new
id each day, and nobody can turn an id back into an address. "Visitors" over a
week is therefore the sum of each day's visitors.
"""

import hashlib
import hmac
import logging
import re
import secrets
from urllib.parse import urlsplit

from django.conf import settings
from django.utils import timezone

from core.redis_util import get_redis
from core.throttling import client_ip

from .models import SiteEvent

logger = logging.getLogger(__name__)

_SALT_S = 2 * 86400

BOTS = re.compile(r"bot|crawl|spider|slurp|headless|lighthouse|preview|facebookexternalhit|curl|python|wget", re.I)

BROWSE, TRIP, REGISTER = "Browse trips", "Trip page", "Create account"
_PAGES = [
    (r"/", "Home"),
    (r"/treks", BROWSE),
    (r"/treks/(?P<slug>[^/]+)", TRIP),
    (r"/host/.+", "Host profile"),
    (r"/login", "Sign in"),
    (r"/register", REGISTER),
    (r"/(forgot-password|verify-email)", "Password and email"),
    (r"/join/.+", "Join link"),
    (r"/dashboard", "My trips"),
    (r"/profile", "Own profile"),
    (r"/people/.+", "Person"),
    (r"/connections/chat/.+", "Private chat"),
    (r"/connections", "Connections"),
    (r"/organize/new", "Start a trip"),
    (r"/organize(/.+)?", "Hosting"),
    (r"/trek/.+", "Inside a trip"),
    (r"/uptime", "Site status"),
]
_PAGES = [(re.compile(pattern), name) for pattern, name in _PAGES]


def page_name(path: str) -> tuple[str, str]:
    """(page, trip slug). Only these names are stored: paths hold join codes."""
    path = path.split("?")[0].rstrip("/") or "/"
    for pattern, name in _PAGES:
        if match := pattern.fullmatch(path):
            return name, match.groupdict().get("slug") or ""
    return "Other", ""


def describe_browser(agent: str) -> tuple[str, str, str]:
    """(browser, system, device)"""

    def first(options, fallback):
        return next((name for pattern, name in options if re.search(pattern, agent)), fallback)

    browser = first(
        [(r"Edg", "Edge"), (r"OPR|Opera", "Opera"), (r"SamsungBrowser", "Samsung Internet"),
         (r"Instagram|FBAN|FBAV", "In-app browser"), (r"Firefox|FxiOS", "Firefox"),
         (r"Chrome|CriOS", "Chrome"), (r"Safari", "Safari")],
        "Other",
    )  # fmt: skip
    system = first(
        [(r"iPhone|iPad|iPod", "iOS"), (r"Android", "Android"), (r"Windows", "Windows"),
         (r"Mac OS X", "macOS"), (r"Linux|CrOS", "Linux")],
        "Other",
    )  # fmt: skip
    device = first([(r"iPad|Tablet", "Tablet"), (r"Mobi|iPhone|iPod", "Phone"), (r"Android", "Tablet")], "Computer")
    return browser, system, device


def source_name(referrer: str, campaign: str) -> str:
    """Where a visit came from: a campaign name, a site's host, or Direct."""
    campaign = re.sub(r"[^\w .-]", "", campaign).strip()[:40]
    if campaign:
        return campaign.lower()
    try:
        host = (urlsplit(referrer).hostname or "").removeprefix("www.")
    except ValueError:
        host = ""
    if not host or host == (urlsplit(settings.FRONTEND_URL).hostname or "").removeprefix("www."):
        return "Direct"
    if re.fullmatch(r"google\.[a-z.]+", host):
        return "Google"
    return host[:60]


def clean_term(term: str) -> str:
    """The search as typed, or nothing when it looks like contact details."""
    term = " ".join(term.lower().split())[:60]
    if "@" in term or len(re.sub(r"\D", "", term)) >= 7:
        return ""
    return term


def _visitor(request) -> str:
    redis = get_redis()
    key = f"panel:salt:{timezone.localdate().isoformat()}"
    salt = redis.get(key)
    if not salt:
        redis.set(key, secrets.token_hex(16), nx=True, ex=_SALT_S)
        salt = redis.get(key)
    message = f"{client_ip(request)}|{request.META.get('HTTP_USER_AGENT', '')}"
    return hmac.new(salt.encode(), message.encode(), hashlib.sha256).hexdigest()[:16]


def record(request, kind: str, **fields) -> bool:
    """Store one event. Never raises: counting must not break the page."""
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        fields.setdefault("user", user)
    agent = request.META.get("HTTP_USER_AGENT", "")
    if not settings.PANEL_COUNTERS or not agent or BOTS.search(agent):
        return False
    try:
        browser, system, device = describe_browser(agent)
        SiteEvent.objects.create(
            kind=kind, visitor=_visitor(request), browser=browser, system=system, device=device, **fields
        )
        return True
    except Exception:  # noqa: BLE001
        logger.warning("Site event not counted", exc_info=True)
        return False
