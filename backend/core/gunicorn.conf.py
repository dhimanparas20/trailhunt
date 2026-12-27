"""Gunicorn production config (used when GUNICORN_RELOAD is not set).

Access log skips successful /ping/ healthchecks (compose polls every ~10s);
failures still show. WhiteNoise serves static from DJANGO_STATIC_ROOT.
"""

import logging
import os

bind = "0.0.0.0:8000"
workers = int(os.getenv("GUNICORN_WORKERS", "2"))
# Threads mostly wait on the network (slow phones uploading photos, storage).
threads = int(os.getenv("GUNICORN_THREADS", "16"))
timeout = int(os.getenv("GUNICORN_TIMEOUT", "60"))
graceful_timeout = 30
max_requests = int(os.getenv("GUNICORN_MAX_REQUESTS", "1000"))
max_requests_jitter = 50
accesslog = "-"
errorlog = "-"

# Attach to the gunicorn access logger itself so both the CLI dev path and
# this config path get the filter (no dictConfig reset involved).
from core.logging_filters import SkipPingAccessFilter  # noqa: E402

logging.getLogger("gunicorn.access").addFilter(SkipPingAccessFilter())
