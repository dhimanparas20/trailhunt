"""Shared Huey instance for TrailHunt background jobs.

Import contract: this module is imported both from inside a running Django
process (views enqueue jobs) and by the standalone ``huey_consumer`` process
(compose ``huey`` service). The consumer needs Django set up before task
modules can touch ORM models, so ``django.setup()`` runs here when apps are
not ready yet — it is a no-op inside an already-booted Django process.
"""

import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "core.settings")

import django  # noqa: E402
from django.apps import apps  # noqa: E402

if not apps.ready:
    django.setup()

from django.conf import settings  # noqa: E402
from huey import RedisExpireHuey  # noqa: E402

# Results are only looked at on /admin/tasks/, so they expire after a day.
huey = RedisExpireHuey(
    "trailhunt",
    url=settings.REDIS_URL,
    store_none=True,
    # Periodic sweep crontab runs on the container clock (TZ=Asia/Kolkata).
    utc=False,
)
