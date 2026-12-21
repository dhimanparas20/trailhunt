"""Consistent API error shape (BACKEND.md 12).

Every DRF error response becomes::

    {"message": "human readable summary", "errors": {…original detail…}}

Field-level detail is preserved under ``errors`` for form binding; the
``message`` is what a toast shows. Stack traces and internals never reach
the client (unhandled exceptions fall through to Django's 500).
"""

import logging

from rest_framework import exceptions
from rest_framework.views import exception_handler as drf_exception_handler

logger = logging.getLogger(__name__)


def _message_from_detail(detail) -> str:
    """Flatten a DRF detail object/list into one readable sentence."""
    if isinstance(detail, str):
        return detail
    if isinstance(detail, (list, tuple)):
        return "; ".join(str(item) for item in detail)
    if isinstance(detail, dict):
        parts = []
        for field, errors in detail.items():
            first = errors[0] if isinstance(errors, (list, tuple)) and errors else errors
            parts.append(f"{field}: {first}")
        return "; ".join(parts) or "Invalid request."
    return str(detail)


def api_exception_handler(exc, context):
    """Wrap DRF errors in the {message, errors} envelope."""
    response_obj = drf_exception_handler(exc, context)
    if response_obj is None:
        # Unhandled: log with context, let Django's 500 machinery answer.
        logger.exception("Unhandled API exception on %s: %s", context.get("view"), exc)
        return None

    if isinstance(exc, exceptions.NotAuthenticated):
        message = "Sign in required."
    elif isinstance(exc, exceptions.PermissionDenied):
        message = "You do not have permission to do that."
    elif isinstance(exc, exceptions.Throttled):
        message = "Too many requests — slow down and retry shortly."
    else:
        message = _message_from_detail(response_obj.data)

    if response_obj.status_code >= 500:
        message = "Something went wrong on our side. Try again."

    response_obj.data = {"message": message, "errors": response_obj.data}
    return response_obj
