"""Date poll for a trip without dates: hosts propose, members vote, a host picks."""

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, serializers, status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.response import Response

from core.permissions import IsTrekHost, IsTrekMember, _is_host
from core.throttling import SCOPED_THROTTLES
from treks.models import DateOption, Trek, TrekMember

MAX_OPTIONS = 10


class DateOptionSerializer(serializers.Serializer):
    start_date = serializers.DateField()
    end_date = serializers.DateField()

    def validate(self, attrs):
        if attrs["end_date"] < attrs["start_date"]:
            raise serializers.ValidationError({"end_date": "End date cannot be before the start date."})
        if attrs["start_date"] < timezone.localdate():
            raise serializers.ValidationError({"start_date": "Pick a date from today onwards."})
        return attrs


def _state(request, trek) -> dict:
    # People who left or are on hold do not count.
    active = set(
        TrekMember.objects.filter(trek=trek)
        .exclude(role__in=[TrekMember.Role.HELD, TrekMember.Role.LEFT])
        .values_list("user_id", flat=True)
    )
    items = []
    for option in trek.date_options.prefetch_related("voters__profile"):
        voters = [user for user in option.voters.all() if user.pk in active]
        items.append(
            {
                "id": option.pk,
                "start_date": option.start_date,
                "end_date": option.end_date,
                "votes": len(voters),
                "voted": any(user.pk == request.user.pk for user in voters),
                "voters": [user.display_name for user in voters],
            }
        )
    return {"items": items, "can_manage": request.user.is_superuser or _is_host(request.user, trek.slug)}


@api_view(["GET", "POST"])
@permission_classes([permissions.IsAuthenticated, IsTrekMember])
@throttle_classes(SCOPED_THROTTLES)
def date_options(request, trek_slug: str):
    trek = get_object_or_404(Trek, slug=trek_slug)
    if request.method == "GET":
        return Response(_state(request, trek))
    if not (request.user.is_superuser or _is_host(request.user, trek_slug)):
        return Response({"message": IsTrekHost.message}, status=status.HTTP_403_FORBIDDEN)
    data = DateOptionSerializer(data=request.data)
    data.is_valid(raise_exception=True)
    if trek.start_date or trek.end_date:
        raise serializers.ValidationError({"start_date": "This trip already has dates."})
    with transaction.atomic():
        Trek.objects.select_for_update().get(pk=trek.pk)
        if trek.date_options.count() >= MAX_OPTIONS:
            raise serializers.ValidationError({"start_date": f"A poll can offer {MAX_OPTIONS} choices at most."})
        _, created = DateOption.objects.get_or_create(trek=trek, **data.validated_data)
    if not created:
        raise serializers.ValidationError({"start_date": "Those dates are already on the list."})
    return Response(_state(request, trek), status=status.HTTP_201_CREATED)


@api_view(["POST"])
@permission_classes([permissions.IsAuthenticated, IsTrekMember])
@throttle_classes(SCOPED_THROTTLES)
def vote_date_option(request, trek_slug: str, pk: int):
    """Toggle my vote; members may back several ranges."""
    option = get_object_or_404(DateOption.objects.select_related("trek"), pk=pk, trek__slug=trek_slug)
    if option.voters.filter(pk=request.user.pk).exists():
        option.voters.remove(request.user)
    else:
        option.voters.add(request.user)
    return Response(_state(request, option.trek))


@api_view(["POST"])
@permission_classes([permissions.IsAuthenticated, IsTrekHost])
@throttle_classes(SCOPED_THROTTLES)
def choose_date_option(request, trek_slug: str, pk: int):
    """The chosen range becomes the trip's dates and the poll closes."""
    with transaction.atomic():
        option = get_object_or_404(DateOption, pk=pk, trek__slug=trek_slug)
        trek = Trek.objects.select_for_update().get(pk=option.trek_id)
        trek.start_date, trek.end_date = option.start_date, option.end_date
        trek.save(update_fields=["start_date", "end_date", "updated_at"])
        trek.date_options.all().delete()
    return Response(_state(request, trek))


@api_view(["DELETE"])
@permission_classes([permissions.IsAuthenticated, IsTrekHost])
@throttle_classes(SCOPED_THROTTLES)
def delete_date_option(request, trek_slug: str, pk: int):
    get_object_or_404(DateOption, pk=pk, trek__slug=trek_slug).delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


for view in (date_options, vote_date_option, choose_date_option, delete_date_option):
    view.cls.throttle_scope = "write"
