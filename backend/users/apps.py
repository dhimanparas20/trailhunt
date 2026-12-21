"""User app configuration: wires the profile-creation signal."""

from django.apps import AppConfig


class UsersConfig(AppConfig):
    name = "users"
    verbose_name = "Users"

    def ready(self):
        # Import models module to register the post_save profile signal.
        from . import models  # noqa: F401
