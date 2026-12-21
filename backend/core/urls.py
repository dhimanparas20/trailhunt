"""Root URLconf: admin, JWT tokens, versioned API, OpenAPI docs, health."""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView, TokenVerifyView

from core import analytics
from core.feedback import submit_feedback
from core.views import ping

# Register /admin/analytics/ BEFORE the admin URL table is built below —
# path("admin/", admin.site.urls) snapshots get_urls() at list-build time.
analytics.register_analytics()

urlpatterns = [
    path("admin/", admin.site.urls),
    path("ping/", ping, name="ping"),
    # JWT
    path("api/token/", TokenObtainPairView.as_view(), name="token_obtain_pair"),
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
    path("api/v1/", include("notifications.urls")),
    # OpenAPI
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("api/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
    # Platform feedback (anonymous-friendly)
    path("api/v1/feedback/", submit_feedback, name="feedback"),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
