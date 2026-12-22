"""Logging filters: keep the access log readable.

The access log is for **actions and failures**, not traffic measurement
(drf-api-logger already records every API call in the admin):

- Successful GET lines (ping healthchecks, page/feed fetches) are dropped —
  they are the bulk of the noise and carry no event.
- Mutations (POST/PATCH/PUT/DELETE) always log, whatever the status.
- Failures (4xx/5xx) always log, GET or not.
"""

import logging
import re

# gunicorn: '<ip> - - [<time>] "GET /path HTTP/1.1" 200 …'
_QUIET_GET = re.compile(r'"GET [^"]*" [23]\d\d\b')


class QuietAccessFilter(logging.Filter):
    """Drop successful GET access lines; mutations and failures stay."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            return True
        return _QUIET_GET.search(message) is None


# Compatibility alias (settings.py / gunicorn.conf.py import this name).
SkipPingAccessFilter = QuietAccessFilter
