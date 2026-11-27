from django.contrib import messages
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import redirect, render

from teams.forms import InitialSetupForm
from teams.models import Membership, Team


def setup(request):
    if Team.objects.exists():
        raise Http404

    form = InitialSetupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                if Team.objects.exists():
                    raise Http404

                team = Team.objects.create(name=form.cleaned_data["team_name"])
                user = form.save(commit=False)
                user.save()
                Membership.objects.create(
                    team=team,
                    user=user,
                    role=Membership.Role.ADMIN,
                )
        except IntegrityError:
            if Team.objects.exists():
                raise Http404
            form.add_error(None, "Setup could not be completed. Please try again.")
        else:
            messages.success(
                request,
                "Team setup is complete. Sign in with your administrator account.",
            )
            return redirect("login")

    return render(
        request,
        "teams/setup.html",
        {"form": form, "page_title": "Set up your team"},
    )
