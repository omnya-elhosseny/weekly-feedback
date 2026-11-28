from django.conf import settings
from django.db import models

from cycles.models import Cycle


class Feedback(models.Model):
    cycle = models.ForeignKey(
        Cycle,
        on_delete=models.PROTECT,
        related_name="feedback_entries",
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="feedback_entries",
    )
    start_text = models.TextField(blank=True)
    stop_text = models.TextField(blank=True)
    continue_text = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["cycle", "author"],
                name="one_feedback_per_author_per_cycle",
            ),
        ]
        ordering = ["created_at", "pk"]

    def __str__(self):
        return f"Feedback by {self.author} for cycle {self.cycle_id}"
