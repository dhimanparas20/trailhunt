"""Report failed Huey tasks to the admins (consumer process)."""

from huey.signals import SIGNAL_ERROR

from core import alerts
from tasks.huey_app import huey


@huey.signal(SIGNAL_ERROR)
def alert_on_task_error(signal, task, exc=None):
    name = getattr(task, "name", type(task).__name__)
    if name != "send_error_alert":  # it would report its own failure for ever
        alerts.report(exc, where=f"task {name}")
