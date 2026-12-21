"""Interaction routes (mounted at /api/v1/)."""

from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import PollViewSet, conversations_view, thread_view, toggle_reaction

router = DefaultRouter()
router.register(
    r"treks/(?P<trek_slug>[^/.]+)/polls",
    PollViewSet,
    basename="trek-polls",
)

urlpatterns = router.urls + [
    path(
        "treks/<str:trek_slug>/chat/",
        conversations_view,
        name="trek-chat-conversations",
    ),
    path(
        "treks/<str:trek_slug>/chat/<int:user_pk>/",
        thread_view,
        name="trek-chat-thread",
    ),
    path(
        "treks/<str:trek_slug>/react/",
        toggle_reaction,
        name="trek-toggle-reaction",
    ),
]
