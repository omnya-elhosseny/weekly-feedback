from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction

from cycles.models import Cycle
from teams.models import Membership


class ActiveCycleExists(Exception):
    """Raised when an attempt would create another active cycle."""


def start_cycle(user):
    try:
        membership = user.team_membership
    except Membership.DoesNotExist as error:
        raise PermissionDenied from error

    if not membership.is_active or membership.role != Membership.Role.ADMIN:
        raise PermissionDenied

    try:
        with transaction.atomic():
            if Cycle.objects.filter(
                team=membership.team,
                state__in=(Cycle.State.OPEN, Cycle.State.RETROSPECTIVE),
            ).exists():
                raise ActiveCycleExists

            return Cycle.objects.create(team=membership.team)
    except IntegrityError as error:
        if Cycle.objects.filter(
            team=membership.team,
            state__in=(Cycle.State.OPEN, Cycle.State.RETROSPECTIVE),
        ).exists():
            raise ActiveCycleExists from error
        raise
