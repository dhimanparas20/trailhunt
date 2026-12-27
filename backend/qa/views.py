"""Q&A API: members ask and reply; organizer replies become highlighted answers.

Routes (nested):
- GET/POST /treks/{slug}/questions/
- PATCH/DELETE /treks/{slug}/questions/{pk}/          (organizer: hide/restore)
- GET/POST /treks/{slug}/questions/{question_pk}/replies/
- PATCH/DELETE /treks/{slug}/questions/{question_pk}/replies/{pk}/
"""

from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import exceptions, permissions, status
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from core.filters import SafeOrderingFilter
from core.pagination import StandardPagination
from core.params import parse_bool
from core.permissions import IsTrekHost, IsTrekMember, _is_member
from notifications.services import notify
from treks.models import Trek, TrekMember

from .models import Question, Reply
from .serializers import QuestionSerializer, ReplySerializer


def _is_host(user, trek_slug: str) -> bool:
    return user.is_superuser or TrekMember.objects.filter(
        trek__slug=trek_slug, user=user, role=TrekMember.Role.HOST
    ).exists()


class QuestionViewSet(ModelViewSet):
    """Questions on a trek."""

    serializer_class = QuestionSerializer
    pagination_class = StandardPagination
    filter_backends = [DjangoFilterBackend, SafeOrderingFilter]
    ordering_fields = ("created_at",)
    filterset_fields = ("is_hidden",)

    def get_permissions(self):
        if self.action in ("list", "retrieve", "create", "partial_update", "update", "destroy"):
            return [permissions.IsAuthenticated(), IsTrekMember()]
        return [permissions.IsAuthenticated(), IsTrekHost()]

    def get_queryset(self):
        queryset = Question.objects.filter(trek__slug=self.kwargs["trek_slug"]).select_related(
            "trek", "author", "author__profile"
        ).prefetch_related("replies__author__profile", "replies__reactions")
        user = self.request.user
        if not getattr(self, "swagger_fake_view", False) and not _is_host(user, self.kwargs["trek_slug"]):
            queryset = queryset.filter(is_hidden=False)
        return queryset

    def perform_create(self, serializer):
        trek = get_object_or_404(Trek, slug=self.kwargs["trek_slug"])
        if _is_host(self.request.user, trek.slug):
            serializer.save(trek=trek)
        else:
            # Who may reply is the host's call.
            serializer.save(trek=trek, reply_policy=Question.ReplyPolicy.MEMBERS)
        # Push: hosts get pinged for every new question.
        hosts = [
            membership.user
            for membership in trek.members.select_related("user").filter(role=TrekMember.Role.HOST)
        ]
        notify(
            hosts,
            "host_question",
            title=f"New question — {trek.title}",
            body=serializer.instance.body[:160] if serializer.instance else "A participant asked something.",
            url=f"/trek/{trek.slug}/qa",
            trek_title=trek.title,
        )

    def update(self, request, *args, **kwargs):
        """PATCH/PUT: authors edit their body; hosts toggle hide + reply_policy."""
        question = self.get_object()
        is_host = _is_host(request.user, self.kwargs["trek_slug"])
        is_author = question.author_id == request.user.pk
        if not (is_host or is_author):
            raise exceptions.PermissionDenied("You cannot edit this question.")
        # Hosts can also change management fields; authors only the body.
        restricted = {"is_hidden", "reply_policy"}
        if any(key in request.data for key in restricted) and not is_host:
            raise exceptions.PermissionDenied("Only hosts can change those settings.")
        if "body" in request.data and not is_author:
            raise exceptions.PermissionDenied("Only the author can change the text.")
        serializer = self.get_serializer(question, data=request.data, partial=kwargs.get("partial", False))
        serializer.is_valid(raise_exception=True)
        changes = dict(serializer.validated_data)
        if "is_hidden" in request.data:
            changes["is_hidden"] = parse_bool(request.data["is_hidden"], "is_hidden")
        for field, value in changes.items():
            setattr(question, field, value)
        # updated_at drives the "edited" badge, so only a new text bumps it.
        touched = ["updated_at"] if "body" in changes else []
        question.save(update_fields=[*changes, *touched])
        return Response(self.get_serializer(question).data)

    def destroy(self, request, *args, **kwargs):
        """Authors (or hosts) delete their own question."""
        question = self.get_object()
        is_host = _is_host(request.user, self.kwargs["trek_slug"])
        if not (is_host or question.author_id == request.user.pk):
            raise exceptions.PermissionDenied("You cannot delete this question.")
        question.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ReplyViewSet(ModelViewSet):
    """Replies on a question; organizer replies auto-flag as answers."""

    serializer_class = ReplySerializer
    pagination_class = StandardPagination
    filter_backends = [DjangoFilterBackend, SafeOrderingFilter]
    ordering_fields = ("created_at",)
    filterset_fields = ("is_answer",)

    def get_permissions(self):
        if self.action in ("list", "retrieve", "create"):
            return [permissions.IsAuthenticated(), IsTrekMember()]
        # Update/delete rights are resolved inside the handlers.
        return [permissions.IsAuthenticated(), IsTrekMember()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Reply.objects.none()
        queryset = Reply.objects.filter(
            question__trek__slug=self.kwargs["trek_slug"], question__pk=self._question_pk()
        ).select_related("question", "author", "author__profile").prefetch_related("reactions")
        if not _is_host(self.request.user, self.kwargs["trek_slug"]):
            queryset = queryset.filter(question__is_hidden=False)
        return queryset

    def _question_pk(self) -> int:
        try:
            return int(self.kwargs["question_pk"])
        except ValueError:
            raise exceptions.NotFound("Question not found.") from None

    def perform_create(self, serializer):
        question = get_object_or_404(
            Question, pk=self._question_pk(), trek__slug=self.kwargs["trek_slug"]
        )
        is_host = _is_host(self.request.user, self.kwargs["trek_slug"])
        if question.is_hidden and not is_host:
            raise exceptions.NotFound("Question not found.")
        if not is_host and question.reply_policy == Question.ReplyPolicy.HOSTS_ONLY:
            raise exceptions.PermissionDenied("The host allows only hosts to reply on this question.")
        serializer.save(question=question, is_answer=is_host)
        # Push: the asker learns their question got an answer.
        if question.author_id != self.request.user.pk and _is_member(question.author, question.trek.slug):
            notify(
                [question.author],
                "reply_on_my_question",
                title="↩ New reply to your question",
                body=serializer.instance.body[:160] if serializer.instance else "Someone replied on your trip's Q&A.",
                url=f"/trek/{self.kwargs['trek_slug']}/qa",
                trek_title=question.trek.title,
            )

    def update(self, request, *args, **kwargs):
        """PATCH/PUT: authors edit their body; hosts toggle ``is_answer``."""
        reply = self.get_object()
        organizer = _is_host(request.user, self.kwargs["trek_slug"])
        author = reply.author_id == request.user.pk
        if not (organizer or author):
            raise exceptions.PermissionDenied("You cannot edit this reply.")
        if "is_answer" in request.data and not organizer:
            raise exceptions.PermissionDenied("Only hosts can mark answers.")
        if "body" in request.data and not author:
            raise exceptions.PermissionDenied("Only the author can change the text.")
        serializer = self.get_serializer(reply, data=request.data, partial=kwargs.get("partial", False))
        serializer.is_valid(raise_exception=True)
        changes = dict(serializer.validated_data)
        if "is_answer" in request.data:
            changes["is_answer"] = parse_bool(request.data["is_answer"], "is_answer")
        for field, value in changes.items():
            setattr(reply, field, value)
        # updated_at drives the "edited" badge, so only a new text bumps it.
        touched = ["updated_at"] if "body" in changes else []
        reply.save(update_fields=[*changes, *touched])
        return Response(self.get_serializer(reply).data)

    def destroy(self, request, *args, **kwargs):
        reply = self.get_object()
        organizer = _is_host(request.user, self.kwargs["trek_slug"])
        author = reply.author_id == request.user.pk
        if not (organizer or author):
            raise exceptions.PermissionDenied("You cannot delete this reply.")
        return super().destroy(request, *args, **kwargs)
