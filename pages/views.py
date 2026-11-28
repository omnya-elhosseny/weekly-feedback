from django.shortcuts import render

from cycles.models import Cycle
from teams.decorators import active_team_member_required
from teams.models import Membership, Team


def home(request):
    return render(
        request,
        "pages/home.html",
        {"page_title": "Weekly feedback", "setup_available": not Team.objects.exists()},
    )


@active_team_member_required
def dashboard(request):
    is_team_admin = request.team_membership.role == Membership.Role.ADMIN
    retrospective_cycle = Cycle.objects.filter(
        team=request.team_membership.team,
        state=Cycle.State.RETROSPECTIVE,
    ).first()
    return render(
        request,
        "pages/dashboard.html",
        {
            "page_title": "Your workspace",
            "is_team_admin": is_team_admin,
            "retrospective_cycle": retrospective_cycle,
        },
    )
