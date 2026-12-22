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
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from core.filters import SafeOrderingFilter
from core.params import parse_bool
from core.parsers import JSONObjectParser
from core.permissions import IsTrekHost, IsTrekMember
from treks.models import Trek, TrekMember

from .models import GeneralItem, ItemCompletion, PersonalItem
from .serializers import GeneralItemSerializer, MyChecklistItemSerializer, PersonalItemSerializer


def _require_member(user, trek_slug: str) -> None:
    """403 unless the user is an active member of this trek (or is a superuser).

    HELD and LEFT members keep their row but lose workspace access
    (mirrors ``core.permissions.IsTrekMember``).
    """
    if not user.is_superuser and not TrekMember.objects.filter(
        trek__slug=trek_slug, user=user
    ).exclude(role__in=[TrekMember.Role.HELD, TrekMember.Role.LEFT]).exists():
        raise exceptions.PermissionDenied("You are not a participant of this trek.")


class GeneralItemViewSet(ModelViewSet):
    """Shared items: members read (with their assignments), hosts manage."""

    serializer_class = GeneralItemSerializer
    parser_classes = [JSONObjectParser, MultiPartParser, FormParser]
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
        # Push: the assigned participant learns they're carrying this.
        from notifications.services import notify

        item = serializer.instance
        if item.assigned_to is not None:
            notify(
                [item.assigned_to.user],
                "gear_assigned",
                title=f"🎒 You're carrying: {item.name[:60]}",
                body=f"{self.request.user.display_name} assigned you a shared item on {trek.title}.",
                url=f"/trek/{trek.slug}/checklist",
                trek_title=trek.title,
            )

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
            done = parse_bool(request.data.get("done", False), "done")
            item.done = done
            item.done_by = request.user if done else None
            item.save(update_fields=["done", "done_by", "updated_at"])
            return Response(self.get_serializer(item).data)
        if not is_host:
            raise exceptions.PermissionDenied("Only trek hosts can edit shared items.")
        previous_assignee = item.assigned_to
        response = super().partial_update(request, *args, **kwargs)
        # Push: if the host changed the assignee, tell the new carrier.
        if "assigned_to" in request.data:
            from notifications.services import notify

            item.refresh_from_db()
            if item.assigned_to is not None and (
                previous_assignee is None or item.assigned_to.user_id != previous_assignee.user_id
            ):
                notify(
                    [item.assigned_to.user],
                    "gear_assigned",
                    title=f"🎒 You're carrying: {item.name[:60]}",
                    body=f"{request.user.display_name} assigned you a shared item on {item.trek.title}.",
                    url=f"/trek/{item.trek.slug}/checklist",
                    trek_title=item.trek.title,
                )
        return response


class PersonalItemViewSet(ModelViewSet):
    """Packing items: host templates (for all / one member) plus each
    member's own private packing list.

    - hosts: full management, but they never see members' private items.
    - members: create/update/delete their OWN private items only.
    """

    serializer_class = PersonalItemSerializer
    permission_classes = [permissions.IsAuthenticated, IsTrekMember]
    parser_classes = [JSONObjectParser, MultiPartParser, FormParser]
    filter_backends = [DjangoFilterBackend, SafeOrderingFilter]
    filterset_fields = ("category", "applies_to_all")
    ordering_fields = ("category", "name", "created_at")

    def _is_host(self) -> bool:
        user = self.request.user
        return user.is_superuser or TrekMember.objects.filter(
            trek__slug=self.kwargs["trek_slug"], user=user, role=TrekMember.Role.HOST
        ).exists()

    def get_queryset(self):
        base = PersonalItem.objects.filter(trek__slug=self.kwargs["trek_slug"]).select_related("member")
        user = self.request.user
        if getattr(self, "swagger_fake_view", False) or self._is_host():
            # Hosts see templates they coordinate plus their own private items —
            # never members' private items.
            return base.filter(Q(is_private=False) | Q(member_id=user.pk))
        return base.filter(Q(applies_to_all=True) | Q(member=user))

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["trek_slug"] = self.kwargs.get("trek_slug")
        context["request_user"] = self.request.user
        return context

    def perform_create(self, serializer):
        trek = get_object_or_404(Trek, slug=self.kwargs["trek_slug"])
        if self._is_host():
            serializer.save(trek=trek, created_by=self.request.user)
        else:
            # Members may only add their own private packing items.
            serializer.save(
                trek=trek,
                created_by=self.request.user,
                is_private=True,
                applies_to_all=False,
                member=self.request.user,
            )

    def perform_update(self, serializer):
        item = self.get_object()
        if not self._is_host():
            if not (item.is_private and item.member_id == self.request.user.pk):
                raise exceptions.PermissionDenied("You can only edit your own packing items.")
            serializer.save(is_private=True, applies_to_all=False, member=self.request.user)
        else:
            serializer.save()

    def perform_destroy(self, instance):
        if not self._is_host():
            if not (instance.is_private and instance.member_id == self.request.user.pk):
                raise exceptions.PermissionDenied("You can only remove your own packing items.")
        instance.delete()


@api_view(["GET"])
def checklist_progress(request, trek_slug: str):
    """GET /treks/{slug}/checklist/progress/ (hosts) — who has packed what.

    Covers the host's applies-to-all templates only; members' private items
    are never included.
    """
    trek = get_object_or_404(Trek, slug=trek_slug)
    user = request.user
    is_host = user.is_superuser or TrekMember.objects.filter(
        trek=trek, user=user, role=TrekMember.Role.HOST
    ).exists()
    if not is_host:
        raise exceptions.PermissionDenied("Only hosts can see packing progress.")

    items = list(PersonalItem.objects.filter(trek=trek, applies_to_all=True))
    item_ids = [item.pk for item in items]
    completions = {}
    for completion in ItemCompletion.objects.filter(item_id__in=item_ids, checked=True):
        completions.setdefault(completion.user_id, set()).add(completion.item_id)

    rows = []
    active = trek.members.exclude(role__in=[TrekMember.Role.HELD, TrekMember.Role.LEFT])
    for membership in active.select_related("user", "user__profile"):
        packed_ids = completions.get(membership.user_id, set())
        rows.append(
            {
                "user_id": membership.user_id,
                "display_name": membership.user.display_name,
                "avatar_url": getattr(membership.user.profile, "avatar_url", None),
                "role": membership.role,
                "packed": len(packed_ids & set(item_ids)),
                "total": len(item_ids),
            }
        )
    rows.sort(key=lambda row: (row["role"] != "HOST", -(row["packed"] / row["total"] if row["total"] else 1), row["display_name"]))
    return Response({"items": rows})


@api_view(["GET"])
def my_checklist(request, trek_slug: str):
    """GET /treks/{slug}/checklist/ — my packing list with tick state."""
    get_object_or_404(Trek, slug=trek_slug)
    user = request.user
    _require_member(user, trek_slug)

    completions = {
        completion.item_id: completion
        for completion in ItemCompletion.objects.filter(user=user, item__trek__slug=trek_slug)
    }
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

    checked = parse_bool(request.data.get("checked", False), "checked")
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
