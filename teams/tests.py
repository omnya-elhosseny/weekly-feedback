from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse

from teams.models import Membership, Team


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
