from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from teams.models import Membership, Team


def home(request):
    return render(
        request,
        "pages/home.html",
        {"page_title": "Weekly feedback", "setup_available": not Team.objects.exists()},
    )


@login_required
def dashboard(request):
    is_team_admin = False
    try:
        membership = request.user.team_membership
    except Membership.DoesNotExist:
        membership = None
    if membership is not None:
        is_team_admin = (
            membership.is_active and membership.role == Membership.Role.ADMIN
        )
    return render(
        request,
        "pages/dashboard.html",
        {"page_title": "Your workspace", "is_team_admin": is_team_admin},
    )
