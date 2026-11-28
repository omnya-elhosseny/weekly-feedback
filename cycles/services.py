from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.utils import timezone

from cycles.models import Cycle
from teams.models import Membership


class InvalidCycleTransition(Exception):
    """Raised when a cycle cannot move to the requested state."""


class ActiveCycleExists(InvalidCycleTransition):
    """Raised when an attempt would create another active cycle."""


def _active_admin_membership(user):
    try:
        membership = user.team_membership
    except Membership.DoesNotExist as error:
        raise PermissionDenied from error

    if not membership.is_active or membership.role != Membership.Role.ADMIN:
        raise PermissionDenied

    return membership


def start_cycle(user):
    membership = _active_admin_membership(user)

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


@transaction.atomic
def open_retrospective(user, cycle_id):
    membership = _active_admin_membership(user)
    cycle = Cycle.objects.select_for_update().get(
        pk=cycle_id,
        team=membership.team,
    )

    if cycle.state != Cycle.State.OPEN:
        raise InvalidCycleTransition

    cycle.state = Cycle.State.RETROSPECTIVE
    cycle.retrospective_opened_at = timezone.now()
    cycle.save(update_fields=["state", "retrospective_opened_at"])
    return cycle


@transaction.atomic
def close_cycle(user, cycle_id):
    membership = _active_admin_membership(user)
    cycle = Cycle.objects.select_for_update().get(
        pk=cycle_id,
        team=membership.team,
    )
    if cycle.state not in (Cycle.State.OPEN, Cycle.State.RETROSPECTIVE):
        raise InvalidCycleTransition

    cycle.state = Cycle.State.CLOSED
    cycle.closed_at = timezone.now()
    cycle.save(update_fields=["state", "closed_at"])
    return cycle
