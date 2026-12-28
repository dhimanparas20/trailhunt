from django.apps import AppConfig


class PanelConfig(AppConfig):
    name = "panel"
    verbose_name = "Admin panel"

    def ready(self):
        from . import trace

        trace.connect()
