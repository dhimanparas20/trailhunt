"""Q&A models: participant questions + threaded replies (organizer answers highlighted)."""

from django.conf import settings
from django.contrib.contenttypes.fields import GenericRelation
from django.db import models


class Question(models.Model):
    """A participant's question on a trek."""

    class ReplyPolicy(models.TextChoices):
        MEMBERS = "MEMBERS", "Anyone on the trip can reply"
        HOSTS_ONLY = "HOSTS_ONLY", "Only hosts can reply"

    trek = models.ForeignKey("treks.Trek", on_delete=models.CASCADE, related_name="questions")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="questions"
    )
    body = models.TextField()
    is_hidden = models.BooleanField(default=False)
    # Host decides per question whether replies are host-only or open.
    reply_policy = models.CharField(
        max_length=12, choices=ReplyPolicy.choices, default=ReplyPolicy.MEMBERS
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        verbose_name = "question"
        verbose_name_plural = "questions"

    def __str__(self) -> str:
        return f"{self.author.display_name} on {self.trek.title}: {self.body[:40]}"


class Reply(models.Model):
    """An answer/reply on a question; organizer replies are flagged as answers."""

    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="replies")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="replies")
    body = models.TextField()
    is_answer = models.BooleanField(default=False)
    reactions = GenericRelation("interactions.Reaction")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("created_at",)
        verbose_name = "reply"
        verbose_name_plural = "replies"

    def __str__(self) -> str:
        return f"{self.author.display_name} → {self.question.body[:30]}"
