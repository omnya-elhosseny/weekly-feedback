"""URL configuration for the minimal project."""

from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

from cycles.views import cycle_controls, cycle_history, historical_board
from feedback.views import board, edit, remove, submit
from health.views import health_check
from pages.views import dashboard, home
from teams.views import (
    accept_invitation,
    invitation_management,
    member_management,
    remove_member,
    schedule_settings,
    setup,
)

urlpatterns = [
    path("", home, name="home"),
    path("login/", LoginView.as_view(template_name="registration/login.html"), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("dashboard/", dashboard, name="dashboard"),
    path("team/cycle/", cycle_controls, name="cycle_controls"),
    path("team/cycles/history/", cycle_history, name="cycle_history"),
    path("team/cycles/<int:cycle_id>/history/", historical_board, name="historical_board"),
    path("feedback/submit/", submit, name="feedback_submission"),
    path("cycles/<int:cycle_id>/board/", board, name="retrospective_board"),
    path("feedback/<int:feedback_id>/edit/", edit, name="feedback_edit"),
    path("feedback/<int:feedback_id>/delete/", remove, name="feedback_delete"),
    path("setup/", setup, name="setup"),
    path("team/members/", member_management, name="member_management"),
    path("team/invitations/", invitation_management, name="invitation_management"),
    path("team/schedule/", schedule_settings, name="schedule_settings"),
    path(
        "invitations/<str:token>/accept/",
        accept_invitation,
        name="invitation_accept",
    ),
    path(
        "team/members/<int:membership_id>/remove/",
        remove_member,
        name="remove_member",
    ),
    path("health/", health_check, name="health_check"),
]
