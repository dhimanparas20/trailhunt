"""User account routes (mounted at /api/v1/)."""

from django.urls import path

from .email_views import (
    email_verify_confirm,
    email_verify_send,
    password_reset_confirm,
    password_reset_request,
)
from .host_views import (
    MyHostLinksView,
    create_review,
    delete_my_link,
    host_profile,
    my_socials,
    reply_to_review,
    trek_reviews,
)
from .views import ChangePasswordView, DeleteAccountView, GoogleAuthView, LogoutView, MeView, RegisterView

urlpatterns = [
    path("auth/register/", RegisterView.as_view(), name="auth-register"),
    path("auth/google/", GoogleAuthView.as_view(), name="auth-google"),
    path("auth/logout/", LogoutView.as_view(), name="auth-logout"),
    path("users/me/", MeView.as_view(), name="users-me"),
    path("users/me/delete/", DeleteAccountView.as_view(), name="users-me-delete"),
    path("users/me/password/", ChangePasswordView.as_view(), name="users-me-password"),
    path("auth/password/reset/", password_reset_request, name="password-reset"),
    path("auth/password/reset/confirm/", password_reset_confirm, name="password-reset-confirm"),
    path("users/me/email/verify/send/", email_verify_send, name="email-verify-send"),
    path("users/me/email/verify/", email_verify_confirm, name="email-verify"),
    # Host profile + links + reviews
    path("hosts/<int:user_id>/", host_profile, name="host-profile"),
    path("hosts/<int:host_id>/reviews/", create_review, name="host-review-create"),
    path("reviews/<int:review_id>/reply/", reply_to_review, name="host-review-reply"),
    path("users/me/socials/", my_socials, name="my-socials"),
    path("users/me/links/", MyHostLinksView.as_view(), name="my-host-links"),
    path("users/me/links/<int:pk>/", delete_my_link, name="my-host-link-delete"),
    # Trek-level reviews
    path("treks/<str:slug>/reviews/", trek_reviews, name="trek-reviews"),
]
