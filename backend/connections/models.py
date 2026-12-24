"""Connections between people: requests, blocks and private chat.

A pair of people shares at most one ``Connection`` row, whoever asked first
(the unique constraint works on the unordered pair). Rejected rows stay: they
drive the "declined" list and the cooldown before the same person may ask again.
"""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Greatest, Least

from core.fields import EncryptedTextField


class ConnectionQuerySet(models.QuerySet):
    def between(self, a, b):
        return self.filter(Q(requester=a, receiver=b) | Q(requester=b, receiver=a))

    def involving(self, user):
        return self.filter(Q(requester=user) | Q(receiver=user))

    def accepted(self):
        return self.filter(status=Connection.Status.ACCEPTED)


class Connection(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        ACCEPTED = "ACCEPTED", "Accepted"
        REJECTED = "REJECTED", "Rejected"

    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="connections_requested"
    )
    receiver = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="connections_received"
    )
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    # Optional hello sent along with the request.
    message = EncryptedTextField(max_length=200, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    # When the latest request was sent (a row is reused after a rejection).
    requested_at = models.DateTimeField()
    responded_at = models.DateTimeField(null=True, blank=True)

    objects = ConnectionQuerySet.as_manager()

    class Meta:
        ordering = ("-requested_at", "-id")
        constraints = [
            models.UniqueConstraint(
                Least("requester", "receiver"), Greatest("requester", "receiver"), name="one_connection_per_pair"
            ),
            models.CheckConstraint(condition=~Q(requester=models.F("receiver")), name="no_self_connection"),
        ]
        indexes = [
            models.Index(fields=("receiver", "status")),
            models.Index(fields=("requester", "status")),
        ]
        verbose_name = "connection"
        verbose_name_plural = "connections"

    def __str__(self):
        return f"Connection {self.requester_id} -> {self.receiver_id} ({self.status})"

    def other(self, user):
        return self.receiver if self.requester_id == user.pk else self.requester


class Block(models.Model):
    """``blocker`` never wants to hear from ``blocked``: hides both from each other."""

    blocker = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="blocks_made")
    blocked = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="blocks_received")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-id")
        constraints = [
            models.UniqueConstraint(fields=("blocker", "blocked"), name="one_block_per_pair"),
        ]
        verbose_name = "block"
        verbose_name_plural = "blocks"

    def __str__(self):
        return f"Block {self.blocker_id} -> {self.blocked_id}"


class ChatMessage(models.Model):
    """A private message between two connected people (no trip involved).

    Trip threads are ``interactions.DirectMessage``. Rows hang off the two
    people, not the connection, so history survives a disconnect.
    """

    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="chat_sent")
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="chat_received")
    body = EncryptedTextField(max_length=2000)
    reply_to = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="replies")
    # Soft delete: unsend keeps the bubble but blanks the content.
    deleted_at = models.DateTimeField(null=True, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("id",)
        indexes = [
            models.Index(fields=("sender", "recipient", "id")),
            models.Index(fields=("recipient", "read_at")),
        ]
        verbose_name = "chat message"
        verbose_name_plural = "chat messages"

    def __str__(self):
        return f"Chat message #{self.pk}"

    @property
    def visible_body(self) -> str:
        """The text to show anywhere: empty once unsent."""
        return "" if self.deleted_at else self.body
