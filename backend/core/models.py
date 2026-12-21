"""Core models: shared infrastructure tables."""

from django.db import models


class RateLimitCounter(models.Model):
    """One fixed-window rate-limit bucket (core.throttling).

    ``key`` = ``{scope}:{sha256(ident)[:24]}:{window_index}`` — no PII in key
    names (BACKEND.md 30). ``expires_at`` drives opportunistic cleanup.
    """

    key = models.CharField(max_length=96, unique=True, editable=False)
    count = models.PositiveIntegerField(default=1)
    expires_at = models.BigIntegerField(db_index=True)

    class Meta:
        verbose_name = "rate-limit counter"
        verbose_name_plural = "rate-limit counters"

    def __str__(self) -> str:
        return f"{self.key} = {self.count}"
