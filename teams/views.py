import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, logout
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from teams.decorators import active_admin_required

from teams.forms import (
    InitialSetupForm,
    InvitationAcceptanceForm,
    InvitationForm,
    MemberCreationForm,
    TeamScheduleForm,
)
from teams.models import Invitation, Membership, Team, TeamSchedule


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


def _invitation_digest(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _usable_invitation(token):
    queryset = Invitation.objects.select_related("team")
    return queryset.filter(
        token_digest=_invitation_digest(token),
        accepted_at__isnull=True,
        expires_at__gt=timezone.now(),
    ).first()


@active_admin_required
@require_http_methods(["GET", "POST"])
def invitation_management(request):
    team = request.team_membership.team
    if request.method == "POST":
        form = InvitationForm(request.POST)
        if form.is_valid():
            email = form.cleaned_data["email"]
            user_model = get_user_model()
            existing_user = user_model._default_manager.filter(
                **{f"{user_model.get_email_field_name()}__iexact": email}
            ).first()
            can_create_invitation = True
            if existing_user is not None:
                membership = Membership.objects.filter(user=existing_user).first()
                if membership and (
                    membership.is_active or membership.role != Membership.Role.MEMBER
                ):
                    form.add_error(
                        "email",
                        "This email cannot be invited to another active team account.",
                    )
                    can_create_invitation = False

            if can_create_invitation:
                now = timezone.now()
                token = secrets.token_urlsafe(32)
                expires_at = now + timedelta(seconds=settings.TEAM_INVITATION_TTL_SECONDS)
                with transaction.atomic():
                    Invitation.objects.filter(
                        team=team,
                        email__iexact=email,
                        accepted_at__isnull=True,
                    ).update(expires_at=now)
                    invitation = Invitation.objects.create(
                        team=team,
                        email=email,
                        token_digest=_invitation_digest(token),
                        invited_by=request.user,
                        expires_at=expires_at,
                    )
                acceptance_url = request.build_absolute_uri(
                    reverse("invitation_accept", args=[token])
                )
                try:
                    sent_count = send_mail(
                        subject=f"Invitation to join {team.name}",
                        message=(
                            f"You have been invited to join {team.name}. "
                            f"Create your member account using this one-time link: {acceptance_url}\n\n"
                            f"The link expires in {settings.TEAM_INVITATION_TTL_SECONDS // 3600} hours."
                        ),
                        from_email=settings.DEFAULT_FROM_EMAIL,
                        recipient_list=[email],
                        fail_silently=False,
                    )
                    if sent_count != 1:
                        raise RuntimeError("No invitation email was delivered.")
                except Exception:
                    invitation.expires_at = now
                    invitation.save(update_fields=["expires_at"])
                    form.add_error(None, "The invitation email could not be sent. Please try again.")
                else:
                    messages.success(request, f"Invitation sent to {email}.")
                    return redirect("invitation_management")

    else:
        form = InvitationForm()

    invitations = Invitation.objects.filter(
        team=team,
        accepted_at__isnull=True,
        expires_at__gt=timezone.now(),
    )
    return render(
        request,
        "teams/invitations.html",
        {
            "form": form,
            "invitation_expiry_hours": settings.TEAM_INVITATION_TTL_SECONDS // 3600,
            "invitations": invitations,
            "page_title": "Email invitations",
        },
    )


@require_http_methods(["GET", "POST"])
def accept_invitation(request, token):
    invitation = _usable_invitation(token)
    if invitation is None:
        return HttpResponseBadRequest(
            "This invitation link is invalid, expired, or already used."
        )

    form = InvitationAcceptanceForm(request.POST or None, invitation=invitation)
    if request.method == "POST" and form.is_valid():
        token_digest = _invitation_digest(token)
        user_model = get_user_model()
        with transaction.atomic():
            locked_invitation = Invitation.objects.select_for_update().filter(
                token_digest=token_digest,
                accepted_at__isnull=True,
                expires_at__gt=timezone.now(),
            ).first()
            if locked_invitation is None:
                return HttpResponseBadRequest(
                    "This invitation link is invalid, expired, or already used."
                )

            email_field = user_model.get_email_field_name()
            user = user_model._default_manager.filter(
                **{f"{email_field}__iexact": locked_invitation.email}
            ).first()
            if user is not None and (user.is_superuser or user.is_staff):
                return HttpResponseBadRequest(
                    "This invitation link is invalid, expired, or already used."
                )

            membership = (
                Membership.objects.select_for_update().filter(user=user).first()
                if user is not None
                else None
            )
            if membership and (
                membership.team_id != locked_invitation.team_id
                or membership.role != Membership.Role.MEMBER
                or membership.is_active
            ):
                return HttpResponseBadRequest(
                    "This invitation link is invalid, expired, or already used."
                )

            if user is None:
                user = user_model()
                setattr(user, user_model.USERNAME_FIELD, form.cleaned_data["username"])
                setattr(user, email_field, locked_invitation.email)
            else:
                setattr(user, user_model.USERNAME_FIELD, form.cleaned_data["username"])
                setattr(user, email_field, locked_invitation.email)
            user.set_password(form.cleaned_data["password1"])
            user.is_active = True
            user.save()

            if membership is None:
                Membership.objects.create(
                    team=locked_invitation.team,
                    user=user,
                    role=Membership.Role.MEMBER,
                    is_active=True,
                )
            else:
                membership.is_active = True
                membership.save(update_fields=["is_active"])

            locked_invitation.accepted_at = timezone.now()
            locked_invitation.save(update_fields=["accepted_at"])

        logout(request)
        messages.success(request, "Your team account is ready. Sign in to continue.")
        return redirect("login")

    return render(
        request,
        "teams/accept_invitation.html",
        {
            "email": invitation.email,
            "form": form,
            "page_title": "Accept team invitation",
        },
    )
