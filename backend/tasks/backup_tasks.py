"""Nightly database backup (02:30 on the worker clock, IST)."""

import logging

from huey import crontab

from core import backups
from tasks.huey_app import huey

logger = logging.getLogger("core.backups")


@huey.periodic_task(crontab(hour="2", minute="30"))
def nightly_backup_task() -> dict | None:
    if not backups.configured():
        return None
    try:
        return backups.run_backup()
    except Exception:
        logger.exception("Database backup failed")
        raise
