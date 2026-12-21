"""Whitelisted filters for the public trek browse (BACKEND.md 48)."""

from django_filters import rest_framework as dfilters

from .models import Trek


class PublicTrekFilter(dfilters.FilterSet):
    """?difficulty=HARD&status=PLANNING on /treks/public/."""

    difficulty = dfilters.ChoiceFilter(choices=Trek.Difficulty.choices)
    status = dfilters.ChoiceFilter(choices=Trek.Status.choices)

    class Meta:
        model = Trek
        fields = ("difficulty", "status")
