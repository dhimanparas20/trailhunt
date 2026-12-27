"""Checks and rate limits shared by the trip upload endpoints."""

from rest_framework import serializers

from core.throttling import SCOPED_THROTTLES

MAX_COVER_BYTES = 5 * 1024 * 1024
_MP4_FAMILY = (".mp4", ".mov", ".m4v")


class UploadThrottleMixin:
    """Requests that carry files spend the ``upload`` budget; plain edits keep
    ``edit_scope`` (none by default)."""

    throttle_classes = SCOPED_THROTTLES
    edit_scope: str | None = None

    def get_throttles(self):
        # Read off the header: the body must not be parsed before the limit applies.
        is_upload = (self.request.content_type or "").startswith("multipart/")
        self.throttle_scope = "upload" if is_upload else self.edit_scope
        return super().get_throttles()


def _head(file, size: int) -> bytes:
    file.seek(0)
    try:
        return file.read(size)
    finally:
        file.seek(0)


def check_video(file):
    """The extension is only a claim: the first bytes must be a video container."""
    name = (file.name or "").lower()
    head = _head(file, 12)
    if name.endswith(_MP4_FAMILY):
        valid = head[4:8] == b"ftyp"
    elif name.endswith(".webm"):
        valid = head.startswith(b"\x1a\x45\xdf\xa3")
    else:
        raise serializers.ValidationError("Videos must be MP4, WebM, or MOV.")
    if not valid:
        raise serializers.ValidationError("This file is not a real MP4, WebM or MOV video.")
    return file


def check_plan_file(file):
    """PDFs must be PDFs, and markdown must be text."""
    if (file.name or "").lower().endswith(".pdf"):
        # Some tools write a byte-order mark or blank lines first.
        if not _head(file, 64).lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"%PDF-"):
            raise serializers.ValidationError("This file is not a real PDF.")
        return file
    try:
        if any(b"\0" in chunk for chunk in file.chunks()):
            raise serializers.ValidationError("Markdown files must be plain text (UTF-8).")
    finally:
        file.seek(0)
    return file
