import hashlib
import re
from datetime import timedelta

from django.contrib.auth import authenticate, get_user_model
from django.core import mail
from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from teams.models import Invitation, Membership, Team, TeamSchedule


class TeamSetupTests(TestCase):
    def setUp(self):
        self.setup_url = reverse("setup")
        self.valid_data = {
            "team_name": "Platform Team",
            "username": "first-admin",
            "password1": "Saxophone!Maple47",
            "password2": "Saxophone!Maple47",
        }

    def test_uninitialized_installation_shows_setup_form(self):
        response = self.client.get(self.setup_url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Team name")
        self.assertContains(response, "Username")
        self.assertContains(response, "Password")
        self.assertContains(response, 'name="csrfmiddlewaretoken"')

    def test_valid_setup_creates_team_and_designated_admin_who_can_sign_in(self):
        response = self.client.post(self.setup_url, self.valid_data)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("login"))
        self.assertEqual(Team.objects.count(), 1)
        self.assertEqual(Membership.objects.count(), 1)

        team = Team.objects.get()
        membership = Membership.objects.select_related("user").get()
        self.assertEqual(team.name, "Platform Team")
        self.assertEqual(membership.team, team)
        self.assertEqual(membership.role, Membership.Role.ADMIN)
        self.assertTrue(membership.is_active)
        self.assertTrue(membership.user.check_password("Saxophone!Maple47"))
        self.assertNotEqual(membership.user.password, "Saxophone!Maple47")

        login_page = self.client.get(reverse("login"))
        self.assertContains(login_page, "Team setup is complete")
        login_response = self.client.post(
            reverse("login"),
            {"username": "first-admin", "password": "Saxophone!Maple47"},
        )
        self.assertRedirects(login_response, reverse("dashboard"))

    def test_invalid_input_creates_no_team_or_account(self):
        invalid_data = {
            **self.valid_data,
            "team_name": "",
            "password2": "a-different-password",
        }

        response = self.client.post(self.setup_url, invalid_data)

        self.assertEqual(response.status_code, 200)
        self.assertIn("team_name", response.context["form"].errors)
        self.assertIn("password2", response.context["form"].errors)
        self.assertEqual(Team.objects.count(), 0)
        self.assertEqual(get_user_model().objects.count(), 0)
        self.assertEqual(Membership.objects.count(), 0)

    def test_weak_password_is_rejected_without_creating_records(self):
        response = self.client.post(
            self.setup_url,
            {
                **self.valid_data,
                "password1": "password",
                "password2": "password",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("password2", response.context["form"].errors)
        self.assertEqual(Team.objects.count(), 0)
        self.assertEqual(get_user_model().objects.count(), 0)

    def test_setup_is_unavailable_after_initialization_for_any_user(self):
        self.client.post(self.setup_url, self.valid_data)
        admin = get_user_model().objects.get(username="first-admin")
        self.client.force_login(admin)
        original_counts = (
            Team.objects.count(),
            get_user_model().objects.count(),
            Membership.objects.count(),
        )

        self.assertEqual(self.client.get(self.setup_url).status_code, 404)
        self.assertEqual(
            self.client.post(
                self.setup_url,
                {
                    **self.valid_data,
                    "username": "second-admin",
                },
            ).status_code,
            404,
        )
        self.assertEqual(
            (
                Team.objects.count(),
                get_user_model().objects.count(),
                Membership.objects.count(),
            ),
            original_counts,
        )

    def test_setup_form_enforces_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.get(self.setup_url)

        denied = client.post(self.setup_url, self.valid_data)

        self.assertEqual(denied.status_code, 403)
        self.assertEqual(Team.objects.count(), 0)
        self.assertEqual(get_user_model().objects.count(), 0)


class TeamModelTests(TestCase):
    def test_team_can_be_created_and_has_a_singleton_primary_key(self):
        team = Team.objects.create(name="Platform")

        self.assertEqual(team.pk, 1)
        self.assertEqual(str(team), "Platform")

    def test_second_team_is_rejected_by_the_database(self):
        Team.objects.create(name="Platform")

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Team.objects.create(name="Another team")

    def test_team_with_non_singleton_id_is_rejected(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Team.objects.create(id=2, name="Another team")


class MembershipModelTests(TestCase):
    def setUp(self):
        self.team = Team.objects.create(name="Platform")
        self.user_model = get_user_model()

    def create_user(self, username):
        return self.user_model.objects.create_user(
            username=username,
            password="test-password",
        )

    def test_membership_uses_supported_roles_and_defaults_to_member(self):
        membership = Membership.objects.create(
            team=self.team,
            user=self.create_user("member"),
        )

        self.assertEqual(membership.role, Membership.Role.MEMBER)
        self.assertTrue(membership.is_active)
        self.assertEqual(membership.user.team_membership, membership)

    def test_user_can_have_only_one_membership(self):
        user = self.create_user("member")
        Membership.objects.create(team=self.team, user=user)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Membership.objects.create(team=self.team, user=user)

    def test_only_one_active_administrator_is_allowed(self):
        Membership.objects.create(
            team=self.team,
            user=self.create_user("admin-one"),
            role=Membership.Role.ADMIN,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Membership.objects.create(
                    team=self.team,
                    user=self.create_user("admin-two"),
                    role=Membership.Role.ADMIN,
                )

    def test_removed_administrator_can_be_replaced(self):
        Membership.objects.create(
            team=self.team,
            user=self.create_user("former-admin"),
            role=Membership.Role.ADMIN,
            is_active=False,
        )

        current_admin = Membership.objects.create(
            team=self.team,
            user=self.create_user("current-admin"),
            role=Membership.Role.ADMIN,
        )

        self.assertTrue(current_admin.is_active)

    def test_database_rejects_unsupported_roles(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Membership.objects.create(
                    team=self.team,
                    user=self.create_user("unsupported-role"),
                    role="owner",
                )


class MemberManagementTests(TestCase):
    def setUp(self):
        self.team = Team.objects.create(name="Platform")
        self.admin = get_user_model().objects.create_user(
            username="admin",
            password="Admin!StrongerPassword47",
        )
        self.admin_membership = Membership.objects.create(
            team=self.team,
            user=self.admin,
            role=Membership.Role.ADMIN,
        )
        self.member_data = {
            "username": "new-member",
            "password1": "Saxophone!Maple47",
            "password2": "Saxophone!Maple47",
        }
        self.client.force_login(self.admin)

    def create_member(self, username="member"):
        user = get_user_model().objects.create_user(
            username=username,
            password="Member!Password734",
        )
        membership = Membership.objects.create(
            team=self.team,
            user=user,
            role=Membership.Role.MEMBER,
        )
        return user, membership

    def test_admin_creates_active_member_who_can_log_in_without_email(self):
        response = self.client.post(
            reverse("member_management"), self.member_data
        )

        self.assertRedirects(response, reverse("member_management"))
        user = get_user_model().objects.get(username="new-member")
        membership = Membership.objects.get(user=user)
        self.assertTrue(user.is_active)
        self.assertTrue(user.check_password("Saxophone!Maple47"))
        self.assertNotEqual(user.password, "Saxophone!Maple47")
        self.assertEqual(membership.team, self.team)
        self.assertEqual(membership.role, Membership.Role.MEMBER)
        self.assertTrue(membership.is_active)
        self.assertIsNotNone(
            authenticate(username="new-member", password="Saxophone!Maple47")
        )
        member_client = Client()
        self.assertTrue(
            member_client.login(username="new-member", password="Saxophone!Maple47")
        )
        self.assertEqual(member_client.get(reverse("dashboard")).status_code, 200)
        self.assertEqual(mail.outbox, [])

    def test_duplicate_username_shows_error_without_creating_account(self):
        original_counts = (get_user_model().objects.count(), Membership.objects.count())

        response = self.client.post(
            reverse("member_management"),
            {**self.member_data, "username": "admin"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("username", response.context["form"].errors)
        self.assertEqual(
            (get_user_model().objects.count(), Membership.objects.count()),
            original_counts,
        )

    def test_invalid_member_password_shows_error_without_creating_account(self):
        response = self.client.post(
            reverse("member_management"),
            {
                **self.member_data,
                "password1": "password",
                "password2": "password",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("password2", response.context["form"].errors)
        self.assertFalse(get_user_model().objects.filter(username="new-member").exists())

    def test_removing_member_deactivates_login_and_preserves_membership(self):
        member, membership = self.create_member()
        member_client = Client()
        self.assertTrue(
            member_client.login(username="member", password="Member!Password734")
        )

        confirmation = self.client.get(
            reverse("remove_member", args=[membership.pk])
        )
        self.assertEqual(confirmation.status_code, 200)
        self.assertTrue(Membership.objects.get(pk=membership.pk).is_active)

        response = self.client.post(
            reverse("remove_member", args=[membership.pk])
        )

        self.assertRedirects(response, reverse("member_management"))
        membership.refresh_from_db()
        member.refresh_from_db()
        self.assertFalse(membership.is_active)
        self.assertFalse(member.is_active)
        self.assertEqual(member_client.get(reverse("dashboard")).status_code, 302)
        self.assertIsNone(
            authenticate(username="member", password="Member!Password734")
        )

    def test_admin_cannot_remove_designated_administrator(self):
        for method in (self.client.get, self.client.post):
            response = method(
                reverse("remove_member", args=[self.admin_membership.pk])
            )
            self.assertEqual(response.status_code, 404)

        self.admin.refresh_from_db()
        self.admin_membership.refresh_from_db()
        self.assertTrue(self.admin.is_active)
        self.assertTrue(self.admin_membership.is_active)

    def test_anonymous_users_cannot_manage_members(self):
        member, membership = self.create_member()
        anonymous_client = Client()

        self.assertEqual(
            anonymous_client.post(
                reverse("member_management"), self.member_data
            ).status_code,
            302,
        )
        self.assertEqual(
            anonymous_client.post(
                reverse("remove_member", args=[membership.pk])
            ).status_code,
            302,
        )
        member.refresh_from_db()
        membership.refresh_from_db()
        self.assertTrue(member.is_active)
        self.assertTrue(membership.is_active)

    def test_ordinary_members_cannot_manage_members(self):
        member, membership = self.create_member()
        member_client = Client()
        self.assertTrue(
            member_client.login(username="member", password="Member!Password734")
        )

        self.assertEqual(member_client.get(reverse("member_management")).status_code, 403)
        self.assertEqual(
            member_client.post(
                reverse("member_management"), self.member_data
            ).status_code,
            403,
        )
        self.assertEqual(
            member_client.post(
                reverse("remove_member", args=[membership.pk])
            ).status_code,
            403,
        )
        self.assertEqual(get_user_model().objects.count(), 2)
        self.assertTrue(member.is_active)
        self.assertTrue(membership.is_active)

    def test_member_management_post_actions_require_csrf(self):
        member, membership = self.create_member()
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.admin)
        csrf_client.get(reverse("member_management"))

        create_response = csrf_client.post(
            reverse("member_management"),
            {**self.member_data, "username": "blocked-member"},
        )
        self.assertEqual(create_response.status_code, 403)

        csrf_client.get(reverse("remove_member", args=[membership.pk]))
        remove_response = csrf_client.post(
            reverse("remove_member", args=[membership.pk])
        )
        self.assertEqual(remove_response.status_code, 403)
        self.assertTrue(member.is_active)
        self.assertTrue(membership.is_active)
        self.assertFalse(
            get_user_model().objects.filter(username="blocked-member").exists()
        )


class TeamScheduleSettingsTests(TestCase):
    def setUp(self):
        self.team = Team.objects.create(name="Platform")
        user_model = get_user_model()
        self.admin = user_model.objects.create_user(
            username="admin", password="Admin!StrongerPassword47"
        )
        Membership.objects.create(
            team=self.team, user=self.admin, role=Membership.Role.ADMIN
        )
        self.member = user_model.objects.create_user(
            username="member", password="Member!Password734"
        )
        Membership.objects.create(
            team=self.team, user=self.member, role=Membership.Role.MEMBER
        )
        self.client.force_login(self.admin)
        self.url = reverse("schedule_settings")
        self.valid_schedule = {
            "cycle_start_time": "09:00",
            "retrospective_open_time": "15:30",
            "cycle_close_time": "17:00",
            "timezone": "Africa/Cairo",
        }

    def test_admin_can_save_and_view_weekly_local_times(self):
        response = self.client.post(self.url, self.valid_schedule)

        self.assertRedirects(response, self.url)
        schedule = TeamSchedule.objects.get(team=self.team)
        self.assertEqual(schedule.cycle_start_time.strftime("%H:%M"), "09:00")
        self.assertEqual(schedule.retrospective_open_time.strftime("%H:%M"), "15:30")
        self.assertEqual(schedule.cycle_close_time.strftime("%H:%M"), "17:00")
        self.assertEqual(schedule.timezone, "Africa/Cairo")

        page = self.client.get(self.url)
        self.assertContains(page, "Africa/Cairo")
        self.assertContains(page, 'value="09:00"')
        self.assertContains(page, 'value="15:30"')

    def test_invalid_timezone_and_clock_times_are_rejected(self):
        bad_timezone = self.client.post(
            self.url,
            {**self.valid_schedule, "timezone": "Mars/Olympus_Mons"},
        )
        self.assertEqual(bad_timezone.status_code, 200)
        self.assertContains(bad_timezone, "Enter a valid IANA timezone.")
        self.assertFalse(TeamSchedule.objects.exists())

        bad_time = self.client.post(
            self.url,
            {**self.valid_schedule, "cycle_start_time": "25:00"},
        )
        self.assertEqual(bad_time.status_code, 200)
        self.assertFalse(TeamSchedule.objects.exists())

        bad_order = self.client.post(
            self.url,
            {
                **self.valid_schedule,
                "retrospective_open_time": "08:00",
            },
        )
        self.assertEqual(bad_order.status_code, 200)
        self.assertContains(bad_order, "Retrospective opening must be after")
        self.assertFalse(TeamSchedule.objects.exists())

    def test_only_designated_admin_can_view_or_change_schedule(self):
        member_client = Client()
        member_client.force_login(self.member)

        self.assertEqual(member_client.get(self.url).status_code, 403)
        self.assertEqual(member_client.post(self.url, self.valid_schedule).status_code, 403)
        self.assertFalse(TeamSchedule.objects.exists())

        anonymous_client = Client()
        self.assertEqual(anonymous_client.get(self.url).status_code, 302)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="weekly-feedback@example.test",
    TEAM_INVITATION_TTL_SECONDS=7200,
)
class InvitationFlowTests(TestCase):
    def setUp(self):
        self.team = Team.objects.create(name="Platform")
        user_model = get_user_model()
        self.admin = user_model.objects.create_user(
            username="admin",
            email="admin@example.test",
            password="Admin!StrongerPassword47",
        )
        Membership.objects.create(
            team=self.team, user=self.admin, role=Membership.Role.ADMIN
        )
        self.member = user_model.objects.create_user(
            username="member",
            email="member@example.test",
            password="Member!Password734",
        )
        self.member_membership = Membership.objects.create(
            team=self.team, user=self.member, role=Membership.Role.MEMBER
        )
        self.client.force_login(self.admin)
        self.url = reverse("invitation_management")
        mail.outbox.clear()

    def create_invitation(self, email="invitee@example.test"):
        response = self.client.post(self.url, {"email": email})
        self.assertRedirects(response, self.url)
        self.assertEqual(len(mail.outbox), 1)
        token_match = re.search(
            r"/invitations/([^/]+)/accept/", mail.outbox[-1].body
        )
        self.assertIsNotNone(token_match)
        return Invitation.objects.get(email=email), token_match.group(1)

    def accept(self, token, username="new-member"):
        return Client().post(
            reverse("invitation_accept", args=[token]),
            {
                "username": username,
                "password1": "Saxophone!Cedar84",
                "password2": "Saxophone!Cedar84",
            },
        )

    def test_admin_sends_single_use_expiring_invitation_and_member_can_join(self):
        invitation, token = self.create_invitation()

        self.assertEqual(mail.outbox[0].to, [invitation.email])
        self.assertIn("one-time", mail.outbox[0].body)
        self.assertEqual(invitation.token_digest, invitation.token_digest.lower())
        self.assertNotEqual(invitation.token_digest, token)
        lifetime = invitation.expires_at - invitation.created_at
        self.assertLessEqual(lifetime, timedelta(seconds=7200))
        self.assertGreater(lifetime, timedelta(seconds=7199))

        accepted = self.accept(token)

        self.assertRedirects(accepted, reverse("login"))
        user = get_user_model().objects.get(username="new-member")
        self.assertEqual(user.email, invitation.email)
        self.assertTrue(user.is_active)
        membership = Membership.objects.get(user=user)
        self.assertEqual(membership.team, self.team)
        self.assertEqual(membership.role, Membership.Role.MEMBER)
        self.assertTrue(membership.is_active)
        login_client = Client()
        self.assertTrue(
            login_client.login(
                username="new-member", password="Saxophone!Cedar84"
            )
        )
        invitation.refresh_from_db()
        self.assertIsNotNone(invitation.accepted_at)
        self.assertEqual(Client().get(reverse("invitation_accept", args=[token])).status_code, 400)

    def test_invalid_and_expired_links_cannot_activate_an_account(self):
        invitation, token = self.create_invitation()
        invitation.expires_at = timezone.now() - timedelta(seconds=1)
        invitation.save(update_fields=["expires_at"])

        expired = self.accept(token)
        invalid = Client().get(reverse("invitation_accept", args=["not-a-valid-token"]))

        self.assertEqual(expired.status_code, 400)
        self.assertEqual(invalid.status_code, 400)
        self.assertFalse(get_user_model().objects.filter(username="new-member").exists())
        self.assertEqual(Membership.objects.count(), 2)

    def test_invitation_reactivates_an_inactive_member_account(self):
        former_member = get_user_model().objects.create_user(
            username="former-member",
            email="former@example.test",
            password="Former!Password734",
            is_active=False,
        )
        former_membership = Membership.objects.create(
            team=self.team,
            user=former_member,
            role=Membership.Role.MEMBER,
            is_active=False,
        )
        _, token = self.create_invitation("former@example.test")

        response = self.accept(token, username="former-member")

        self.assertRedirects(response, reverse("login"))
        former_member.refresh_from_db()
        former_membership.refresh_from_db()
        self.assertTrue(former_member.is_active)
        self.assertTrue(former_membership.is_active)
        self.assertEqual(Membership.objects.filter(user=former_member).count(), 1)

    def test_only_admin_can_send_invites_and_active_accounts_cannot_be_reinvited(self):
        member_client = Client()
        member_client.force_login(self.member)

        self.assertEqual(member_client.get(self.url).status_code, 403)
        self.assertEqual(
            member_client.post(self.url, {"email": "person@example.test"}).status_code,
            403,
        )
        duplicate = self.client.post(self.url, {"email": self.member.email})

        self.assertEqual(duplicate.status_code, 200)
        self.assertContains(duplicate, "This email cannot be invited")
        self.assertEqual(Invitation.objects.count(), 0)
        self.assertEqual(mail.outbox, [])

    def test_acceptance_never_creates_an_administrator(self):
        token = "opaque-administrator-test-token"
        Invitation.objects.create(
            team=self.team,
            email=self.admin.email,
            token_digest=hashlib.sha256(token.encode()).hexdigest(),
            invited_by=self.admin,
            expires_at=timezone.now() + timedelta(hours=1),
        )

        response = self.accept(token, username="second-admin")

        self.assertEqual(response.status_code, 400)
        self.assertFalse(get_user_model().objects.filter(username="second-admin").exists())
        self.assertEqual(Membership.objects.filter(role=Membership.Role.ADMIN).count(), 1)
