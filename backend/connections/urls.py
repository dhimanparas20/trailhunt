"""People + connections routes (mounted at /api/v1/)."""

from django.urls import path

from . import views

urlpatterns = [
    path("people/<int:user_id>/", views.person_view, name="person"),
    path("people/<int:user_id>/connect/", views.connect_view, name="person-connect"),
    path("people/<int:user_id>/respond/", views.respond_view, name="person-respond"),
    path("people/<int:user_id>/block/", views.block_view, name="person-block"),
    path("connections/", views.connections_view, name="connections"),
    path("connections/requests/", views.requests_view, name="connection-requests"),
    path("connections/suggestions/", views.suggestions_view, name="connection-suggestions"),
    path("connections/blocked/", views.blocked_view, name="connection-blocked"),
    path("connections/summary/", views.summary_view, name="connection-summary"),
    path("connections/chats/", views.chats_view, name="connection-chats"),
    path("connections/chats/<int:user_id>/", views.chat_view, name="connection-chat"),
    path("connections/chats/<int:user_id>/<int:message_id>/", views.unsend_view, name="connection-chat-unsend"),
]
