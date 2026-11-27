from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase

from teams.models import Membership, Team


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
