from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from teams.models import Team


def home(request):
    return render(
        request,
        "pages/home.html",
        {"page_title": "Weekly feedback", "setup_available": not Team.objects.exists()},
    )


@login_required
def dashboard(request):
    return render(request, "pages/dashboard.html", {"page_title": "Your workspace"})
