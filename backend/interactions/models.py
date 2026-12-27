"""Interaction models: WhatsApp-style polls, host↔member direct chat,
and emoji reactions attachable to any chat/Q&A object.

Everything is trek-scoped: only members of the trek in the URL reach these.
"""

from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey, GenericRelation
from django.contrib.contenttypes.models import ContentType
from django.db import models
from django.utils import timezone

from core.fields import EncryptedTextField


class Poll(models.Model):
    """A group poll (WhatsApp-style); ``Trek.allow_member_polls`` says who can create one."""

    trek = models.ForeignKey("treks.Trek", on_delete=models.CASCADE, related_name="polls")
    question = models.CharField(max_length=240)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="polls_created")
    allow_multiple = models.BooleanField(default=False)
    # Anonymous polls show counts only — never who voted.
    is_anonymous = models.BooleanField(default=False)
    closed = models.BooleanField(default=False)
    # Optional auto-close deadline; polls past this moment read as closed.
    closes_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        verbose_name = "poll"
        verbose_name_plural = "polls"

    @property
    def is_effectively_closed(self) -> bool:
        if self.closed:
            return True
        return bool(self.closes_at and timezone.now() >= self.closes_at)

    def __str__(self):
        return f"Poll on {self.trek.title}: {self.question[:40]}"


class PollOption(models.Model):
    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name="options")
    text = models.CharField(max_length=120)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ("sort_order", "id")
        verbose_name = "poll option"
        verbose_name_plural = "poll options"

    def __str__(self):
        return f"{self.text} @ {self.poll.question[:30]}"


class PollVote(models.Model):
    """One member's vote for one option (multi-vote polls add several rows)."""

    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name="votes")
    option = models.ForeignKey(PollOption, on_delete=models.CASCADE, related_name="votes")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="poll_votes")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("option", "user"), name="unique_vote_per_option_user"),
        ]
        verbose_name = "poll vote"
        verbose_name_plural = "poll votes"

    def __str__(self):
        return f"{self.user.display_name} → {self.option.text}"


class DirectMessage(models.Model):
    """A private 1:1 message between a member and a host of the trek."""

    trek = models.ForeignKey("treks.Trek", on_delete=models.CASCADE, related_name="direct_messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="dm_sent")
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="dm_received")
    body = EncryptedTextField(max_length=1000)
    # Soft delete: unsend keeps the bubble but blanks the content.
    deleted_at = models.DateTimeField(null=True, blank=True)
    # Optional quoted message this one replies to.
    reply_to = models.ForeignKey(
        "self", on_delete=models.SET_NULL, null=True, blank=True, related_name="replies"
    )
    read_at = models.DateTimeField(null=True, blank=True)
    reactions = GenericRelation("interactions.Reaction")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at",)
        indexes = [
            models.Index(fields=("trek", "sender", "recipient")),
            models.Index(fields=("trek", "recipient", "read_at")),
        ]
        verbose_name = "direct message"
        verbose_name_plural = "direct messages"

    @property
    def visible_body(self) -> str:
        """The text to show anywhere: empty once unsent."""
        return "" if self.deleted_at else self.body

    def __str__(self):
        return f"DM {self.sender.display_name} → {self.recipient.display_name}"


class Reaction(models.Model):
    """An emoji reaction (toggle per user+emoji) on any trek-scoped object."""

    class Emoji(models.TextChoices):
        HEART = "HEART", "❤️ Heart"
        LIKE = "LIKE", "👍 Like"
        SMILE = "SMILE", "😄 Smile"
        WOW = "WOW", "😮 Wow"
        PARTY = "PARTY", "🎉 Party"
        ANGRY = "ANGRY", "😡 Angry"
        # Legacy entries kept so old reactions keep resolving; the FE bar
        # shows the six above.
        CRY = "CRY", "😢 Cry"
        SAD = "SAD", "🙁 Sad"

    trek = models.ForeignKey("treks.Trek", on_delete=models.CASCADE, related_name="reactions")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reactions")
    emoji = models.CharField(max_length=8, choices=Emoji.choices)
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveIntegerField()
    target = GenericForeignKey("content_type", "object_id")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("user", "content_type", "object_id", "emoji"),
                name="unique_reaction_per_user_target_emoji",
            ),
        ]
        indexes = [models.Index(fields=("content_type", "object_id"), name="reaction_target_idx")]
        verbose_name = "reaction"
        verbose_name_plural = "reactions"

    def __str__(self):
        return f"{self.user.display_name} {self.emoji} on {self.content_type}"
