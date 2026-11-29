from django.conf import settings
from django.db import models
from django.db.models import Q


class Team(models.Model):
    # The fixed primary key and check constraint make a second team impossible
    # even when rows are written outside the setup view.
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    name = models.CharField(max_length=150)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(id=1), name="team_singleton_id_is_one"
            ),
        ]

    def __str__(self):
        return self.name


class TeamSchedule(models.Model):
    """Optional weekly recurrence settings, interpreted in the team's timezone."""

    team = models.OneToOneField(
        Team,
        on_delete=models.CASCADE,
        related_name="schedule",
    )
    cycle_start_time = models.TimeField()
    retrospective_open_time = models.TimeField()
    cycle_close_time = models.TimeField()
    timezone = models.CharField(max_length=64, default="UTC")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Weekly schedule for {self.team} ({self.timezone})"


class Invitation(models.Model):
    team = models.ForeignKey(
        Team,
        on_delete=models.CASCADE,
        related_name="invitations",
    )
    email = models.EmailField(max_length=254)
    token_digest = models.CharField(max_length=64, unique=True)
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="sent_team_invitations",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Invitation for {self.email}"


class Membership(models.Model):
    class Role(models.TextChoices):
        ADMIN = "admin", "Administrator"
        MEMBER = "member", "Member"

    team = models.ForeignKey(
        Team,
        on_delete=models.PROTECT,
        related_name="memberships",
    )
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="team_membership",
    )
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.MEMBER)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(role__in=["admin", "member"]),
                name="membership_role_is_supported",
            ),
            models.UniqueConstraint(
                fields=["team"],
                condition=Q(role="admin", is_active=True),
                name="one_active_team_administrator",
            ),
        ]

    def __str__(self):
        return f"{self.user} ({self.get_role_display()})"
