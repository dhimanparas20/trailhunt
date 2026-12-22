"""Shared trek-scoped permissions.

Trek content endpoints are nested under ``/api/v1/treks/{trek_slug}/…``; these
permissions resolve the trek from the URL and check membership. Superusers
(platform admins) always pass. Models are imported lazily to avoid
app-loading cycles.
"""

from rest_framework import permissions


def _is_member(user, slug: str) -> bool:
    from treks.models import TrekMember

    # HELD members and LEFT members keep their record but lose workspace access.
    return TrekMember.objects.filter(trek__slug=slug, user=user).exclude(
        role__in=[TrekMember.Role.HELD, TrekMember.Role.LEFT]
    ).exists()


def _is_host(user, slug: str) -> bool:
    from treks.models import TrekMember

    return TrekMember.objects.filter(trek__slug=slug, user=user, role=TrekMember.Role.HOST).exists()


class IsTrekMember(permissions.BasePermission):
    """Hosts and members of the trek in the URL (or superusers)."""

    message = "You are not a participant of this trek."

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        if user.is_superuser:
            return True
        slug = view.kwargs.get("trek_slug")
        if not slug:
            # No trek in the URL (rare); fall back to plain authentication.
            return True
        return _is_member(user, slug)

    def has_object_permission(self, request, view, obj):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        if user.is_superuser:
            return True
        slug = getattr(obj, "trek_slug", None) or view.kwargs.get("trek_slug")
        if not slug:
            trek = getattr(obj, "trek", None)
            slug = getattr(trek, "slug", None)
        if not slug:
            return False
        return _is_member(user, slug)


class IsTrekHost(permissions.BasePermission):
    """Hosts of the trek in the URL (or superusers)."""

    message = "Only trek hosts can do that."

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        if user.is_superuser:
            return True
        slug = view.kwargs.get("trek_slug")
        if not slug:
            return True
        return _is_host(user, slug)

    def has_object_permission(self, request, view, obj):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        if user.is_superuser:
            return True
        trek = getattr(obj, "trek", None)
        slug = getattr(trek, "slug", None) or view.kwargs.get("trek_slug")
        if not slug:
            return False
        return _is_host(user, slug)
