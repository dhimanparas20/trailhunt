"""Shared Redis (Valkey) access for throttles, controls and task tracking.

Patterns borrowed from python-playground ``modules/Redis/redis_core_util.py``:
URL validation up front, ONE lazy client per process
(``decode_responses=True``), namespaced keys, pipelines without transactions,
and a health probe for dashboards. Every other module gets its client here —
never ``redis.from_url`` on its own.
"""

import logging
import urllib.parse

logger = logging.getLogger(__name__)

_REDIS_URL_SCHEMES = ("redis", "rediss", "unix")

_client = None


def validate_redis_url(url: str) -> str:
    """Check a Redis URL's structure (scheme + host); returns it cleaned.

    Raises ValueError on empty/malformed URLs or unsupported schemes —
    fail loudly at startup rather than mysteriously on first use.
    """
    if not isinstance(url, str) or not url.strip():
        raise ValueError("Redis connection URL cannot be empty.")
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError as exc:
        raise ValueError(f"Malformed Redis connection URL: {url!r}") from exc
    if parsed.scheme not in _REDIS_URL_SCHEMES:
        raise ValueError(
            f"Unsupported Redis URL scheme {parsed.scheme!r} in {url!r}. "
            f"Expected one of: {', '.join(_REDIS_URL_SCHEMES)}."
        )
    if parsed.scheme != "unix" and not parsed.hostname:
        raise ValueError(f"Redis connection URL is missing a host: {url!r}")
    return url


def get_redis():
    """Lazy process-wide Redis client (decode_responses=True)."""
    global _client
    if _client is None:
        import redis
        from django.conf import settings

        _client = redis.Redis.from_url(
            validate_redis_url(settings.REDIS_URL),
            decode_responses=True,
            socket_timeout=1,
            socket_connect_timeout=1,
        )
    return _client


def pipeline(transaction: bool = False):
    """A pipelined client (no MULTI by default — batch round-trips only)."""
    return get_redis().pipeline(transaction=transaction)


def redis_health() -> dict:
    """Best-effort store stats for dashboards (version, memory, uptime)."""
    try:
        info = get_redis().info()
        return {
            "ok": True,
            "version": info.get("redis_version", "?"),
            "memory": info.get("used_memory_human", "?"),
            "uptime_days": info.get("uptime_in_days", "?"),
            "connected_clients": info.get("connected_clients", "?"),
        }
    except Exception as exc:  # noqa: BLE001 — dashboards degrade, never 500
        return {"ok": False, "error": str(exc)[:200]}


def close() -> None:
    """Close the process client (tests / interpreter shutdown)."""
    global _client
    if _client is not None:
        _client.close()
        _client = None
