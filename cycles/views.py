from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from cycles.models import Cycle
from cycles.services import (
    ActiveCycleExists,
    InvalidCycleTransition,
    close_cycle,
    open_retrospective,
    start_cycle,
)
from teams.decorators import active_admin_required


@active_admin_required
@require_http_methods(["GET", "POST"])
def cycle_controls(request):
    team = request.user.team_membership.team
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "start":
                start_cycle(request.user)
                messages.success(request, "Cycle started.")
            elif action == "open_retrospective":
                open_retrospective(request.user, request.POST.get("cycle_id"))
                messages.success(request, "Retrospective opened.")
            elif action == "close":
                close_cycle(request.user, request.POST.get("cycle_id"))
                messages.success(request, "Cycle closed.")
            else:
                messages.error(request, "Choose a valid cycle action.")
        except ActiveCycleExists:
            messages.error(request, "An active cycle already exists.")
        except InvalidCycleTransition:
            messages.error(request, "That cycle transition is not valid in its current state.")
        except Cycle.DoesNotExist as error:
            raise Http404 from error
        return redirect("cycle_controls")

    active_cycle = Cycle.objects.filter(
        team=team,
        state__in=(Cycle.State.OPEN, Cycle.State.RETROSPECTIVE),
    ).first()
    display_cycle = active_cycle or Cycle.objects.filter(team=team).first()
    return render(
        request,
        "cycles/controls.html",
        {
            "active_cycle": active_cycle,
            "cycle": display_cycle,
            "page_title": "Cycle controls",
        },
    )
