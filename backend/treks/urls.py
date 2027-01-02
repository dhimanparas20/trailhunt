"""Trek routes (mounted at /api/v1/).

Nested viewsets resolve the trek from ``trek_slug`` in the URL; membership
permission checks happen in core.permissions against that slug.
"""

from django.urls import path
from rest_framework.routers import DefaultRouter

from .date_poll import choose_date_option, date_options, delete_date_option, vote_date_option
from .host_inbox import host_inbox
from .views import (
    AnnouncementViewSet,
    HostJoinRequestViewSet,
    MeTreksView,
    MyJoinRequestView,
    PublicTrekViewSet,
    TrekInquiryViewSet,
    TrekLinkViewSet,
    TrekMemberViewSet,
    TrekViewSet,
    TripHighlightViewSet,
    join_requirements_view,
    join_via_code_view,
)

router = DefaultRouter()
router.register("treks/public", PublicTrekViewSet, basename="public-treks")
router.register("treks", TrekViewSet, basename="treks")
router.register(
    r"treks/(?P<trek_slug>[^/.]+)/join-requests",
    HostJoinRequestViewSet,
    basename="trek-join-requests",
)
router.register(r"treks/(?P<trek_slug>[^/.]+)/members", TrekMemberViewSet, basename="trek-members")
router.register(r"treks/(?P<trek_slug>[^/.]+)/links", TrekLinkViewSet, basename="trek-links")
router.register(
    r"treks/(?P<trek_slug>[^/.]+)/highlights", TripHighlightViewSet, basename="trek-highlights"
)
router.register(
    r"treks/(?P<trek_slug>[^/.]+)/announcements", AnnouncementViewSet, basename="trek-announcements"
)
router.register(
    r"treks/(?P<trek_slug>[^/.]+)/inquiries", TrekInquiryViewSet, basename="trek-inquiries"
)

urlpatterns = router.urls + [
    path("treks/<slug:trek_slug>/date-options/", date_options, name="date-options"),
    path("treks/<slug:trek_slug>/date-options/<int:pk>/", delete_date_option, name="date-option"),
    path("treks/<slug:trek_slug>/date-options/<int:pk>/vote/", vote_date_option, name="date-option-vote"),
    path("treks/<slug:trek_slug>/date-options/<int:pk>/choose/", choose_date_option, name="date-option-choose"),
    path("join/<str:code>/", join_via_code_view, name="join-via-code"),
    path("join-requirements/", join_requirements_view, name="join-requirements"),
    path("join-requests/", MyJoinRequestView.as_view(), name="my-join-requests"),
    path("me/treks/", MeTreksView.as_view(), name="me-treks"),
    path("me/host-inbox/", host_inbox, name="host-inbox"),
]
