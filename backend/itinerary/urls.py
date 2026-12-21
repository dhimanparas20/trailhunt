"""Itinerary routes (mounted at /api/v1/)."""

from rest_framework.routers import DefaultRouter

from .views import ItineraryDayViewSet, ItineraryFileViewSet

router = DefaultRouter()
router.register(
    r"treks/(?P<trek_slug>[^/.]+)/itinerary/days",
    ItineraryDayViewSet,
    basename="itinerary-days",
)
router.register(
    r"treks/(?P<trek_slug>[^/.]+)/itinerary/files",
    ItineraryFileViewSet,
    basename="itinerary-files",
)

urlpatterns = router.urls
