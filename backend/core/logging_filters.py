"""Logging filters: keep the access log readable.

The compose healthcheck hits ``GET /ping/`` every ~10s; successful pings are
noise (in60z pattern) — drop them and keep failures visible.
"""

import logging


class SkipPingAccessFilter(logging.Filter):
    """Drop successful healthcheck access lines; failures still log."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            return True
        if "GET /ping/" in message and " 200 " in message:
            return False
        return True
