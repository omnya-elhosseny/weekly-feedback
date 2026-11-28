from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction

from cycles.models import Cycle
from feedback.models import Feedback
from teams.models import Membership


class FeedbackAlreadySubmitted(Exception):
    """Raised when a member already has an entry for the cycle."""


class FeedbackUnavailable(Exception):
    """Raised when the cycle is not accepting feedback."""


@transaction.atomic
def submit_feedback(user, cycle_id, values):
    try:
        membership = user.team_membership
    except Membership.DoesNotExist as error:
        raise PermissionDenied from error

    if not membership.is_active:
        raise PermissionDenied

    cycle = Cycle.objects.select_for_update().get(
        pk=cycle_id,
        team=membership.team,
    )
    if cycle.state not in (Cycle.State.OPEN, Cycle.State.RETROSPECTIVE):
        raise FeedbackUnavailable

    if Feedback.objects.filter(cycle=cycle, author=user).exists():
        raise FeedbackAlreadySubmitted

    try:
        with transaction.atomic():
            return Feedback.objects.create(
                cycle=cycle,
                author=user,
                start_text=values["start_text"],
                stop_text=values["stop_text"],
                continue_text=values["continue_text"],
            )
    except IntegrityError as error:
        if Feedback.objects.filter(cycle=cycle, author=user).exists():
            raise FeedbackAlreadySubmitted from error
        raise


def _editable_feedback(user, feedback_id):
    try:
        membership = user.team_membership
    except Membership.DoesNotExist as error:
        raise PermissionDenied from error

    if not membership.is_active:
        raise PermissionDenied

    cycle_id = Feedback.objects.filter(
        pk=feedback_id,
        author=user,
        cycle__team=membership.team,
    ).values_list("cycle_id", flat=True).first()
    if cycle_id is None:
        raise Feedback.DoesNotExist

    cycle = Cycle.objects.select_for_update().get(
        pk=cycle_id,
        team=membership.team,
    )
    if cycle.state not in (Cycle.State.OPEN, Cycle.State.RETROSPECTIVE):
        raise FeedbackUnavailable

    return Feedback.objects.select_for_update().get(
        pk=feedback_id,
        author=user,
        cycle=cycle,
    )


@transaction.atomic
def edit_feedback(user, feedback_id, values):
    feedback = _editable_feedback(user, feedback_id)
    feedback.start_text = values["start_text"]
    feedback.stop_text = values["stop_text"]
    feedback.continue_text = values["continue_text"]
    feedback.save(update_fields=["start_text", "stop_text", "continue_text", "updated_at"])
    return feedback


@transaction.atomic
def delete_feedback(user, feedback_id):
    feedback = _editable_feedback(user, feedback_id)
    feedback.delete()
