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


@huey.periodic_task(crontab(hour="8", minute="0"))
def backup_age_task() -> None:
    """A second look: a backup that never ran raises no error by itself. The
    failure of this task is what mails the admins."""
    if backups.configured():
        backups.check_age()
