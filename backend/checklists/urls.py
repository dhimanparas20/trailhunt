"""Checklist routes (mounted at /api/v1/)."""

from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import (
    GeneralItemViewSet,
    PersonalItemViewSet,
    checklist_progress,
    my_checklist,
    toggle_checklist_item,
)

router = DefaultRouter()
router.register(
    r"treks/(?P<trek_slug>[^/.]+)/general-items",
    GeneralItemViewSet,
    basename="trek-general-items",
)
router.register(
    r"treks/(?P<trek_slug>[^/.]+)/personal-items",
    PersonalItemViewSet,
    basename="trek-personal-items",
)

urlpatterns = router.urls + [
    path(
        "treks/<str:trek_slug>/checklist/",
        my_checklist,
        name="trek-my-checklist",
    ),
    path(
        "treks/<str:trek_slug>/checklist/progress/",
        checklist_progress,
        name="trek-checklist-progress",
    ),
    path(
        "treks/<str:trek_slug>/checklist/<int:item_pk>/",
        toggle_checklist_item,
        name="trek-checklist-toggle",
    ),
]
