"""Itinerary API: day-by-day plan + plan files.

- Days/files: members read, hosts manage.
- ``content`` streams a markdown file's text (frontend renders it); ``download``
  streams any file (PDFs open inline/attachment). Both require membership.
"""

from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import permissions, status
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from core.filters import SafeOrderingFilter
from core.pagination import StandardPagination
from core.parsers import JSONObjectParser
from core.permissions import IsTrekHost, IsTrekMember
from treks.models import TrekMember
from treks.uploads import UploadThrottleMixin

from .models import ItineraryDay, ItineraryFile
from .serializers import ItineraryDaySerializer, ItineraryFileSerializer

_CONTENT_TYPES = {"PDF": "application/pdf", "MARKDOWN": "text/markdown", "OTHER": "application/octet-stream"}


class ItineraryDayViewSet(UploadThrottleMixin, ModelViewSet):
    """Day-by-day itinerary under /treks/{trek_slug}/itinerary/days/."""

    serializer_class = ItineraryDaySerializer
    pagination_class = StandardPagination
    filter_backends = [DjangoFilterBackend, SafeOrderingFilter]
    ordering_fields = ("day_number", "date")
    filterset_fields = ("date",)

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [permissions.IsAuthenticated(), IsTrekMember()]
        return [permissions.IsAuthenticated(), IsTrekHost()]

    def get_queryset(self):
        return ItineraryDay.objects.filter(trek__slug=self.kwargs["trek_slug"]).select_related("trek")

    def get_serializer_context(self):
        context = super().get_serializer_context()
        from treks.models import Trek

        context["trek"] = get_object_or_404(Trek, slug=self.kwargs["trek_slug"])
        return context

    def perform_create(self, serializer):
        trek = self.get_serializer_context()["trek"]
        serializer.save(trek=trek)
        # Push: participants learn the itinerary changed.
        from notifications.services import notify

        participants = [
            m.user for m in trek.members.select_related("user").filter(role=TrekMember.Role.PARTICIPANT)
        ]
        notify(
            participants,
            "itinerary_updated",
            title=f"📅 Itinerary updated — {trek.title}",
            body=f"{self.request.user.display_name} added Day {serializer.instance.day_number}: {serializer.instance.title}.",
            url=f"/trek/{trek.slug}/itinerary",
            trek_title=trek.title,
        )


class ItineraryFileViewSet(UploadThrottleMixin, ModelViewSet):
    """Plan files under /treks/{trek_slug}/itinerary/files/."""

    serializer_class = ItineraryFileSerializer
    parser_classes = [MultiPartParser, FormParser, JSONObjectParser]
    pagination_class = StandardPagination
    filter_backends = [DjangoFilterBackend, SafeOrderingFilter]
    ordering_fields = ("uploaded_at", "title")
    filterset_fields = ("kind",)

    def get_permissions(self):
        if self.action in ("list", "retrieve", "content", "download"):
            return [permissions.IsAuthenticated(), IsTrekMember()]
        return [permissions.IsAuthenticated(), IsTrekHost()]

    def get_queryset(self):
        return ItineraryFile.objects.filter(trek__slug=self.kwargs["trek_slug"]).select_related(
            "trek", "uploaded_by__profile"
        )

    def get_serializer_context(self):
        context = super().get_serializer_context()
        from treks.models import Trek

        context["trek"] = get_object_or_404(Trek, slug=self.kwargs["trek_slug"])
        return context

    def perform_create(self, serializer):
        trek = self.get_serializer_context()["trek"]
        serializer.save(trek=trek, uploaded_by=self.request.user)
        # Push: participants learn about the new plan document.
        from notifications.services import notify

        participants = [
            m.user for m in trek.members.select_related("user").filter(role=TrekMember.Role.PARTICIPANT)
        ]
        notify(
            participants,
            "new_document",
            title=f"📄 New plan: {serializer.instance.title[:60]}",
            body=f"{self.request.user.display_name} uploaded a document on {trek.title}.",
            url=f"/trek/{trek.slug}/itinerary",
            trek_title=trek.title,
        )

    @action(detail=True, methods=["get"])
    def content(self, request, **kwargs):
        """Markdown files: return their text for client-side rendering."""
        item = self.get_object()
        if item.kind != ItineraryFile.Kind.MARKDOWN:
            return Response(
                {"message": "Only markdown files have inline content."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            with item.file.open("rb") as handle:
                text = handle.read().decode("utf-8", errors="replace")
        except OSError:
            return Response(
                {"message": "File is missing on the server."}, status=status.HTTP_404_NOT_FOUND
            )
        return Response({"filename": item.filename, "content": text, "title": item.title})

    @action(detail=True, methods=["get"])
    def download(self, request, **kwargs):
        """Stream the file (auth members only; no public media URLs)."""
        item = self.get_object()
        try:
            handle = item.file.open("rb")
        except OSError:
            return Response(
                {"message": "File is missing on the server."}, status=status.HTTP_404_NOT_FOUND
            )
        # FileResponse escapes quotes and non-ASCII characters in the file name.
        return FileResponse(
            handle,
            as_attachment=True,
            filename=item.filename,
            content_type=_CONTENT_TYPES.get(item.kind, "application/octet-stream"),
        )
