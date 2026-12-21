"""Standard pagination envelope (BACKEND.md 47).

Every list endpoint returns::

    {"items": [...], "page": 1, "page_size": 20, "total": 137,
     "pages": 7, "next": "…page=2…", "previous": null}

Query params: ``page`` (1-based) and ``page_size`` (default 20, hard max
100 — larger values are clamped, never an error, so a fat-fingered URL
cannot pull a whole collection).
"""

from rest_framework import pagination, response


class StandardPagination(pagination.PageNumberPagination):
    """Page/size pagination with the standard envelope and a hard size cap."""

    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100

    def get_paginated_response(self, data) -> response.Response:
        return response.Response(
            {
                "items": data,
                "page": self.page.number,
                "page_size": self.get_page_size(self.request),
                "total": self.page.paginator.count,
                "pages": self.page.paginator.num_pages,
                "next": self.get_next_link(),
                "previous": self.get_previous_link(),
            }
        )
