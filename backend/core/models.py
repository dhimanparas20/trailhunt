"""Core models: shared infrastructure tables."""

from django.db import models

from core.fields import EncryptedTextField


class Feedback(models.Model):
    """Bug report / feature request / general feedback from any user.

    Anonymous-friendly (email optional). Lands in Django admin for the
    super admin to triage with an is_read toggle.
    """

    name = models.CharField(max_length=120)
    email = EncryptedTextField(blank=True)
    subject = models.CharField(max_length=200)
    content = models.TextField()
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        verbose_name = "feedback"
        verbose_name_plural = "feedback"

    def __str__(self) -> str:
        return f"[{self.subject}] {self.name}"
