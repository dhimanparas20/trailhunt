"""Logging filters: keep the access log readable.

The access log is for **actions and failures**, not traffic measurement
(drf-api-logger already records every API call in the admin):

- Successful GET lines (ping healthchecks, page/feed fetches) are dropped —
  they are the bulk of the noise and carry no event.
- Mutations (POST/PATCH/PUT/DELETE) always log, whatever the status.
- Failures (4xx/5xx) always log, GET or not.
"""

import logging


class QuietAccessFilter(logging.Filter):
    """Drop successful GET access lines; mutations and failures stay."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            return True
        if not message.startswith("GET "):
            return True
        # " 200 " / " 201 " / " 304 " … — anything 2xx/3xx is a quiet success.
        for prefix in (" 2", " 3"):
            if f" {prefix}" in message[4:]:
                return False
        return True


# Compatibility alias (settings.py / gunicorn.conf.py import this name).
SkipPingAccessFilter = QuietAccessFilter
