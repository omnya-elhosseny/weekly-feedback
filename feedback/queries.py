from cycles.models import Cycle
from feedback.models import Feedback


def personal_feedback_queryset(user, membership):
    """Return only entries authored by the requester in their own team."""
    return Feedback.objects.filter(
        author=user,
        cycle__team=membership.team,
    )


def can_view_shared_board(user, membership, cycle):
    """Apply the submit-before-view rule to a shared retrospective board."""
    return (
        membership.is_active
        and membership.team_id == cycle.team_id
        and cycle.state == Cycle.State.RETROSPECTIVE
        and personal_feedback_queryset(user, membership)
        .filter(cycle=cycle)
        .exists()
    )
