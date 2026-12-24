"""Notification routes (mounted at /api/v1/)."""

from django.urls import path

from .views import activity_view, public_key_view, settings_view, subscriptions_view

urlpatterns = [
    path("notifications/", activity_view, name="notifications"),
    path("notifications/public-key/", public_key_view, name="notifications-public-key"),
    path("notifications/settings/", settings_view, name="notifications-settings"),
    path("notifications/subscriptions/", subscriptions_view, name="notifications-subscriptions"),
]
