"""Strict readers for hand-parsed request values.

``bool("false")`` is True and ``int("abc")`` is a 500 — views that read
``request.data`` directly go through these helpers, which answer malformed
input with a field-level 400 instead.
"""

from rest_framework import serializers


def _clean(field: serializers.Field, value, name: str):
    try:
        return field.run_validation(value)
    except serializers.ValidationError as exc:
        raise serializers.ValidationError({name: exc.detail}) from None


def parse_bool(value, name: str) -> bool:
    """Accept JSON booleans and their form spellings ("true", "false", "1", "0")."""
    return _clean(serializers.BooleanField(), value, name)


def parse_int(value, name: str) -> int:
    return _clean(serializers.IntegerField(), value, name)


def parse_text(value, name: str, max_length: int) -> str:
    """Trimmed text; missing/None reads as empty."""
    field = serializers.CharField(allow_blank=True, max_length=max_length)
    return _clean(field, "" if value is None else value, name)
