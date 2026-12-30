"""Root URLconf: admin, JWT tokens, versioned API, OpenAPI docs, health."""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView
from rest_framework_simplejwt.views import TokenRefreshView, TokenVerifyView

from core import analytics, jobs, login_guard
from core.feedback import submit_feedback
from core.uptime import uptime_view
from core.views import LoggedTokenObtainPairView, ping, robots
from treks.share import share_list, share_preview
from treks.sitemap import sitemap

# Register the admin dashboards BEFORE the admin URL table is built below —
# path("admin/", admin.site.urls) snapshots get_urls() at list-build time.
analytics.register_analytics()
jobs.register_jobs()

urlpatterns = [
    path("admin/login/", login_guard.admin_login),
    path("admin/", admin.site.urls),
    path("robots.txt", robots, name="robots"),
    path("ping/", ping, name="ping"),
    path("sitemap.xml", sitemap, name="sitemap"),
    path("share/trips/", share_list, name="share-list"),
    path("share/trips/<slug:slug>/", share_preview, name="share-preview"),
    # Bots and browsers ask the API host for /favicon.ico; the FE only ships
    # favicon.svg — point them there instead of logging a 404.
    path(
        "favicon.ico",
        RedirectView.as_view(url=f"{settings.FRONTEND_URL}/favicon.svg", permanent=True),
        name="favicon",
    ),
    # JWT
    path("api/token/", LoggedTokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("api/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("api/token/verify/", TokenVerifyView.as_view(), name="token_verify"),
    # Versioned API
    path("api/v1/", include("users.urls")),
    path("api/v1/", include("treks.urls")),
    path("api/v1/", include("itinerary.urls")),
    path("api/v1/", include("checklists.urls")),
    path("api/v1/", include("qa.urls")),
    path("api/v1/", include("expenses.urls")),
    path("api/v1/", include("interactions.urls")),
    path("api/v1/", include("connections.urls")),
    path("api/v1/", include("notifications.urls")),
    path("api/v1/", include("panel.urls")),
    # OpenAPI
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("api/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
    # Platform feedback (anonymous-friendly)
    path("api/v1/uptime/", uptime_view, name="uptime"),
    path("api/v1/feedback/", submit_feedback, name="feedback"),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
