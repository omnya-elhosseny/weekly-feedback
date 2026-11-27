from django.contrib.auth.decorators import login_required
from django.shortcuts import render


def home(request):
    return render(request, "pages/home.html", {"page_title": "Weekly feedback"})


@login_required
def dashboard(request):
    return render(request, "pages/dashboard.html", {"page_title": "Your workspace"})
