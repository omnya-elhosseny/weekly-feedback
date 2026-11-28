from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from teams.models import Team


class Cycle(models.Model):
    class State(models.TextChoices):
        OPEN = "open", "Open"
        RETROSPECTIVE = "retrospective", "Retrospective"
        CLOSED = "closed", "Closed"

    team = models.ForeignKey(
        Team,
        on_delete=models.PROTECT,
        related_name="cycles",
    )
    state = models.CharField(
        max_length=16,
        choices=State.choices,
        default=State.OPEN,
    )
    started_at = models.DateTimeField(default=timezone.now)
    retrospective_opened_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    schedule_week = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(state__in=["open", "retrospective", "closed"]),
                name="cycle_state_is_supported",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        state="open",
                        retrospective_opened_at__isnull=True,
                        closed_at__isnull=True,
                    )
                    | Q(
                        state="retrospective",
                        retrospective_opened_at__isnull=False,
                        closed_at__isnull=True,
                    )
                    | Q(state="closed", closed_at__isnull=False)
                ),
                name="cycle_state_timestamps_consistent",
            ),
            models.CheckConstraint(
                condition=(
                    Q(retrospective_opened_at__isnull=True)
                    | Q(retrospective_opened_at__gte=F("started_at"))
                ),
                name="cycle_retrospective_after_start",
            ),
            models.CheckConstraint(
                condition=(Q(closed_at__isnull=True) | Q(closed_at__gte=F("started_at"))),
                name="cycle_close_after_start",
            ),
            models.CheckConstraint(
                condition=(
                    Q(retrospective_opened_at__isnull=True)
                    | Q(closed_at__isnull=True)
                    | Q(closed_at__gte=F("retrospective_opened_at"))
                ),
                name="cycle_close_after_retrospective",
            ),
            models.UniqueConstraint(
                fields=["team"],
                condition=Q(state__in=["open", "retrospective"]),
                name="one_active_cycle_per_team",
            ),
            models.UniqueConstraint(
                fields=["team", "schedule_week"],
                condition=Q(schedule_week__isnull=False),
                name="one_scheduled_cycle_per_team_week",
            ),
        ]

    def __str__(self):
        return f"{self.team}: {self.get_state_display()} cycle from {self.started_at:%Y-%m-%d}"
