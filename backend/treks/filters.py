"""Whitelisted filters for the public trek browse (BACKEND.md 48)."""

from django.db.models import Q
from django.utils import timezone
from django_filters import rest_framework as dfilters

from .models import Trek


class PublicTrekFilter(dfilters.FilterSet):
    """?difficulty=HARD&status=PLANNING&state=Uttarakhand&min_cost=&max_cost= on /treks/public/."""

    difficulty = dfilters.ChoiceFilter(choices=Trek.Difficulty.choices)
    status = dfilters.ChoiceFilter(choices=Trek.Status.choices)
    # Multi-select: ?state=Uttarakhand&state=Himachal%20Pradesh (a single
    # ?state=… still works — MultipleChoiceFilter accepts one or many).
    state = dfilters.MultipleChoiceFilter(choices=Trek.IndianState.choices)
    kind = dfilters.ChoiceFilter(choices=Trek.Kind.choices)
    trip_type = dfilters.CharFilter(field_name="trip_type", lookup_expr="iexact")
    min_cost = dfilters.NumberFilter(field_name="cost_estimate", lookup_expr="gte")
    max_cost = dfilters.NumberFilter(field_name="cost_estimate", lookup_expr="lte")
    hide_completed = dfilters.BooleanFilter(method="filter_hide_completed", help_text="Exclude completed trips.")
    # Landing "upcoming" strip: only trips that have not ended yet.
    upcoming = dfilters.BooleanFilter(method="filter_upcoming", help_text="Only trips ending today or later.")

    class Meta:
        model = Trek
        fields = (
            "difficulty",
            "status",
            "state",
            "kind",
            "trip_type",
            "min_cost",
            "max_cost",
            "hide_completed",
            "upcoming",
        )

    def filter_hide_completed(self, queryset, name, value):
        if value:
            return queryset.exclude(status=Trek.Status.COMPLETED)
        return queryset

    def filter_upcoming(self, queryset, name, value):
        if value:
            today = timezone.localdate()
            # One-day trips often carry only a start date; trips with no
            # dates yet ("to be decided") are still ahead.
            return queryset.filter(
                Q(end_date__gte=today)
                | Q(end_date__isnull=True, start_date__gte=today)
                | Q(end_date__isnull=True, start_date__isnull=True)
            )
        return queryset
