"""Scheduled upkeep: nightly clean-up, finished trips, old file names."""

from huey import crontab

from tasks.huey_app import huey


@huey.periodic_task(crontab(hour="3", minute="30"))
def nightly_maintenance_task() -> list[str]:
    from core import maintenance

    return maintenance.run()


@huey.periodic_task(crontab(hour="4", minute="10"))
def measure_storage_task() -> None:
    from panel import storage

    storage.measure()


@huey.task()
def optimise_database_task() -> None:
    from panel import cleanup

    cleanup.optimise()


@huey.periodic_task(crontab(hour="0", minute="20"))
def complete_ended_trips_task() -> None:
    from treks.services import complete_ended_trips

    complete_ended_trips()


@huey.periodic_task(crontab(minute="37"))
def randomise_old_file_names_task() -> None:
    from itinerary.services import randomise_old_file_names

    randomise_old_file_names(limit=20)
