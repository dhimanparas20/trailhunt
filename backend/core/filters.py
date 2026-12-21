"""Query-param conventions for every list endpoint (BACKEND.md 48).

- Ordering: ``?sort=-created_at,title`` — whitelisted per view via
  ``ordering_fields``; unknown fields are ignored (whitelist, never trust
  field names).
- Search: ``?q=term`` — searches the view's whitelisted ``search_fields``.
"""

from rest_framework import filters


class SafeOrderingFilter(filters.OrderingFilter):
    """OrderingFilter with the house ``sort`` param."""

    ordering_param = "sort"


class SafeSearchFilter(filters.SearchFilter):
    """SearchFilter with the house ``q`` param."""

    search_param = "q"
