"""Platform feedback endpoint (anonymous-friendly, rate-limited)."""

from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from core.throttling import RedisScopedRateThrottle

from .models import Feedback


class FeedbackSerializer(serializers.Serializer):
    """POST /api/v1/feedback/ — bug reports, feature requests, anything."""

    name = serializers.CharField(max_length=120)
    email = serializers.EmailField(required=False, allow_blank=True, default="")
    subject = serializers.CharField(max_length=200)
    content = serializers.CharField(max_length=5000)

    def validate_name(self, value: str) -> str:
        return value.strip()

    def validate_subject(self, value: str) -> str:
        return value.strip()

    def validate_content(self, value: str) -> str:
        return value.strip()


@api_view(["POST"])
@permission_classes([AllowAny])
def submit_feedback(request):
    """POST /api/v1/feedback/ — lands in Django admin for the super admin."""
    from django.db.models import F  # noqa: F401 (unused here, kept for consistency)

    throttle = RedisScopedRateThrottle()
    throttle.scope = "join"  # reuse the 10/h budget
    if not throttle.allow_request(request, type("V", (), {"throttle_scope": "join"})()):
        return Response(
            {"message": "Too many feedback submissions — try again later."},
            status=status.HTTP_429_TOO_MANY_REQUESTS,
        )

    serializer = FeedbackSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    feedback = Feedback.objects.create(
        name=serializer.validated_data["name"],
        email=serializer.validated_data.get("email", ""),
        subject=serializer.validated_data["subject"],
        content=serializer.validated_data["content"],
    )
    return Response(
        {"message": "Thanks — the team will see this.", "id": feedback.pk},
        status=status.HTTP_201_CREATED,
    )
