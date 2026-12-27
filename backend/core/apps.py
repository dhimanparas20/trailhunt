"""App configuration for core (settings, throttling store, shared permissions)."""

from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = "core"
    verbose_name = "Core"

    def ready(self):
        from django.core.signals import got_request_exception

        from . import checks, files, images  # noqa: F401 — checks registers itself
        from .alerts import on_request_exception

        images.connect()
        files.connect()
        got_request_exception.connect(on_request_exception, dispatch_uid="trailhunt-error-alerts")
