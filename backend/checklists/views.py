"""Checklist API.

- GET    /treks/{slug}/checklist/          my personal items + tick state
        (supports ?group_by=category → grouped envelope with per-group progress)
- PATCH  /treks/{slug}/checklist/{item_pk}/  tick/untick my own item {checked: bool}
- CRUD   /treks/{slug}/general-items/       members read (incl. carry
        assignments); hosts manage; assignees may toggle ``done``
- CRUD   /treks/{slug}/personal-items/      hosts manage per-person items
"""

from django.db.models import Q
from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import exceptions, permissions
from rest_framework.decorators import api_view
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from core.filters import SafeOrderingFilter
from core.permissions import IsTrekHost, IsTrekMember
from treks.models import Trek, TrekMember

from .models import GeneralItem, ItemCompletion, PersonalItem
from .serializers import GeneralItemSerializer, MyChecklistItemSerializer, PersonalItemSerializer


def _require_member(user, trek_slug: str) -> None:
    """403 unless the user belongs to this trek (or is a superuser)."""
    if not user.is_superuser and not TrekMember.objects.filter(trek__slug=trek_slug, user=user).exists():
        raise exceptions.PermissionDenied("You are not a participant of this trek.")


class GeneralItemViewSet(ModelViewSet):
    """Shared items: members read (with their assignments), hosts manage."""

    serializer_class = GeneralItemSerializer
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    filter_backends = [DjangoFilterBackend, SafeOrderingFilter]
    filterset_fields = ("category", "done")
    ordering_fields = ("category", "name", "created_at")

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [permissions.IsAuthenticated(), IsTrekMember()]
        if self.action == "partial_update":
            # Assignee rules (toggle-only) are enforced inside partial_update.
            return [permissions.IsAuthenticated(), IsTrekMember()]
        return [permissions.IsAuthenticated(), IsTrekHost()]

    def get_queryset(self):
        return GeneralItem.objects.filter(trek__slug=self.kwargs["trek_slug"]).select_related(
            "assigned_to", "assigned_to__user", "done_by"
        )

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["trek_slug"] = self.kwargs.get("trek_slug")
        return context

    def perform_create(self, serializer):
        trek = get_object_or_404(Trek, slug=self.kwargs["trek_slug"])
        serializer.save(trek=trek, created_by=self.request.user)

    def partial_update(self, request, *args, **kwargs):
        """Assignees may toggle ``done``; anything else needs the organizer."""
        item = self.get_object()
        incoming = set(request.data.keys())
        only_toggle = incoming <= {"done"}
        is_assignee = item.assigned_to is not None and item.assigned_to.user_id == request.user.pk
        is_host = (
            request.user.is_superuser
            or TrekMember.objects.filter(
                trek=item.trek, user=request.user, role=TrekMember.Role.HOST
            ).exists()
        )
        if only_toggle and (is_assignee or is_host):
            done = bool(request.data.get("done", False))
            item.done = done
            item.done_by = request.user if done else None
            item.save(update_fields=["done", "done_by", "updated_at"])
            return Response(self.get_serializer(item).data)
        if not is_host:
            raise exceptions.PermissionDenied("Only trek hosts can edit shared items.")
        return super().partial_update(request, *args, **kwargs)


class PersonalItemViewSet(ModelViewSet):
    """Per-person packing items (organizer-managed; default-for-all or specific)."""

    serializer_class = PersonalItemSerializer
    permission_classes = [permissions.IsAuthenticated, IsTrekHost]
    filter_backends = [DjangoFilterBackend, SafeOrderingFilter]
    filterset_fields = ("category", "applies_to_all")
    ordering_fields = ("category", "name", "created_at")

    def get_queryset(self):
        return PersonalItem.objects.filter(trek__slug=self.kwargs["trek_slug"]).select_related("member")

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["trek_slug"] = self.kwargs.get("trek_slug")
        return context

    def perform_create(self, serializer):
        trek = get_object_or_404(Trek, slug=self.kwargs["trek_slug"])
        serializer.save(trek=trek, created_by=self.request.user)


@api_view(["GET"])
def my_checklist(request, trek_slug: str):
    """GET /treks/{slug}/checklist/ — my packing list with tick state."""
    get_object_or_404(Trek, slug=trek_slug)
    user = request.user
    _require_member(user, trek_slug)

    completions = {completion.item_id: completion for completion in ItemCompletion.objects.filter(user=user)}
    items = sorted(
        PersonalItem.objects.filter(Q(applies_to_all=True) | Q(member=user), trek__slug=trek_slug),
        key=lambda item: (item.category, item.name),
    )
    rows = MyChecklistItemSerializer(items, many=True).data
    for row, item in zip(rows, items, strict=True):
        completion = completions.get(item.pk)
        row["checked"] = bool(completion and completion.checked)
        row["checked_at"] = completion.checked_at if completion and completion.checked else None

    assigned_general = GeneralItem.objects.filter(
        trek__slug=trek_slug, assigned_to__user=user
    ).select_related("assigned_to", "done_by")
    general_rows = GeneralItemSerializer(assigned_general, many=True).data

    total = len(rows)
    packed = sum(1 for row in rows if row["checked"])

    group_by = request.query_params.get("group_by", "").strip().lower()
    if group_by == "category":
        groups: dict[str, dict] = {}
        for row in rows:
            bucket = groups.setdefault(
                row["category"], {"category": row["category"], "items": [], "packed": 0, "total": 0}
            )
            bucket["items"].append(row)
            bucket["total"] += 1
            if row["checked"]:
                bucket["packed"] += 1
        return Response(
            {
                "items": list(groups.values()),
                "grouped_by": "category",
                "progress": {"packed": packed, "total": total},
                "general_items": general_rows,
            }
        )

    return Response(
        {
            "items": rows,
            "progress": {"packed": packed, "total": total},
            "general_items": general_rows,
        }
    )


@api_view(["PATCH"])
def toggle_checklist_item(request, trek_slug: str, item_pk: int):
    """PATCH /treks/{slug}/checklist/{pk}/ {checked: true|false} — my own tick."""
    user = request.user
    item = get_object_or_404(
        PersonalItem.objects.select_related("trek"), pk=item_pk, trek__slug=trek_slug
    )
    _require_member(user, trek_slug)
    if not (item.applies_to_all or item.member_id == user.pk or user.is_superuser):
        # Member-specific items are only visible to their owner + hosts.
        raise exceptions.NotFound("Item not found.")

    checked = bool(request.data.get("checked", False))
    completion, _ = ItemCompletion.objects.get_or_create(
        item=item, user=user, defaults={"checked": checked}
    )
    completion.checked = checked
    completion.save(update_fields=["checked", "checked_at"])
    return Response(
        {
            "id": item.pk,
            "checked": completion.checked,
            "checked_at": completion.checked_at if completion.checked else None,
        }
    )
