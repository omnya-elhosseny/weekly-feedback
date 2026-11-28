from django.contrib import messages
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from teams.decorators import active_admin_required
from teams.forms import InitialSetupForm, MemberCreationForm, TeamScheduleForm
from teams.models import Membership, Team, TeamSchedule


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


@active_admin_required
@require_http_methods(["GET", "POST"])
def member_management(request):
    if request.method == "POST":
        form = MemberCreationForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
                    user = form.save(commit=False)
                    user.is_active = True
                    user.save()
                    Membership.objects.create(
                        team=request.user.team_membership.team,
                        user=user,
                        role=Membership.Role.MEMBER,
                    )
            except IntegrityError:
                form.add_error(None, "The account could not be created. Please try again.")
            else:
                messages.success(request, "Member account created and ready to use.")
                return redirect("member_management")
    else:
        form = MemberCreationForm()

    members = request.user.team_membership.team.memberships.filter(
        role=Membership.Role.MEMBER,
        is_active=True,
    ).select_related("user").order_by("user__username")
    return render(
        request,
        "teams/member_management.html",
        {"form": form, "members": members, "page_title": "Manage team members"},
    )


@active_admin_required
@require_http_methods(["GET", "POST"])
def remove_member(request, membership_id):
    membership = get_object_or_404(
        Membership.objects.select_related("user"),
        pk=membership_id,
        team=request.user.team_membership.team,
        role=Membership.Role.MEMBER,
        is_active=True,
    )

    if request.method == "POST":
        with transaction.atomic():
            membership.is_active = False
            membership.save(update_fields=["is_active"])
            membership.user.is_active = False
            membership.user.save(update_fields=["is_active"])
        messages.success(request, "Member account removed.")
        return redirect("member_management")

    return render(
        request,
        "teams/remove_member.html",
        {"membership": membership, "page_title": "Remove team member"},
    )


@active_admin_required
@require_http_methods(["GET", "POST"])
def schedule_settings(request):
    team = request.team_membership.team
    schedule = TeamSchedule.objects.filter(team=team).first()
    form = TeamScheduleForm(request.POST or None, instance=schedule)
    if request.method == "POST" and form.is_valid():
        saved_schedule = form.save(commit=False)
        saved_schedule.team = team
        saved_schedule.save()
        messages.success(request, "Weekly schedule settings saved.")
        return redirect("schedule_settings")

    return render(
        request,
        "teams/schedule_settings.html",
        {"form": form, "page_title": "Weekly schedule"},
    )
