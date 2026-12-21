"""Whitelisted filters for the public trek browse (BACKEND.md 48)."""

from django_filters import rest_framework as dfilters

from .models import Trek


class PublicTrekFilter(dfilters.FilterSet):
    """?difficulty=HARD&status=PLANNING&state=Uttarakhand&min_cost=&max_cost= on /treks/public/."""

    difficulty = dfilters.ChoiceFilter(choices=Trek.Difficulty.choices)
    status = dfilters.ChoiceFilter(choices=Trek.Status.choices)
    state = dfilters.ChoiceFilter(choices=Trek.IndianState.choices)
    kind = dfilters.ChoiceFilter(choices=Trek.Kind.choices)
    trip_type = dfilters.CharFilter(field_name="trip_type", lookup_expr="iexact")
    min_cost = dfilters.NumberFilter(field_name="cost_estimate", lookup_expr="gte")
    max_cost = dfilters.NumberFilter(field_name="cost_estimate", lookup_expr="lte")
    hide_completed = dfilters.BooleanFilter(method="filter_hide_completed", help_text="Exclude completed trips.")

    class Meta:
        model = Trek
        fields = ("difficulty", "status", "state", "kind", "trip_type", "min_cost", "max_cost", "hide_completed")

    def filter_hide_completed(self, queryset, name, value):
        if value:
            return queryset.exclude(status=Trek.Status.COMPLETED)
        return queryset
