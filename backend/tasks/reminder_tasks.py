"""Daily trip reminders (09:00 on the worker clock)."""

from huey import crontab

from tasks.huey_app import huey


@huey.periodic_task(crontab(hour="9", minute="0"))
def trip_reminder_task() -> int:
    from notifications.reminders import send_trip_reminders

    return send_trip_reminders()
