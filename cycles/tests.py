from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.test import TestCase
from datetime import timedelta

from django.utils import timezone

from cycles.models import Cycle
from cycles.services import ActiveCycleExists, start_cycle
from teams.models import Membership, Team


class CycleStartTests(TestCase):
    def setUp(self):
        self.team = Team.objects.create(name="Platform")
        user_model = get_user_model()
        self.admin = user_model.objects.create_user(
            username="admin", password="Admin!StrongerPassword47"
        )
        Membership.objects.create(
            team=self.team,
            user=self.admin,
            role=Membership.Role.ADMIN,
        )
        self.member = user_model.objects.create_user(
            username="member", password="Member!Password734"
        )
        Membership.objects.create(
            team=self.team,
            user=self.member,
            role=Membership.Role.MEMBER,
        )

    def test_admin_start_creates_open_cycle_with_aware_start_time(self):
        before_start = timezone.now()

        cycle = start_cycle(self.admin)

        self.assertEqual(cycle.team, self.team)
        self.assertEqual(cycle.state, Cycle.State.OPEN)
        self.assertTrue(timezone.is_aware(cycle.started_at))
        self.assertGreaterEqual(cycle.started_at, before_start)
        self.assertIsNone(cycle.retrospective_opened_at)
        self.assertIsNone(cycle.closed_at)

    def test_member_cannot_start_cycle(self):
        with self.assertRaises(PermissionDenied):
            start_cycle(self.member)

        self.assertEqual(Cycle.objects.count(), 0)

    def test_user_without_membership_cannot_start_cycle(self):
        user = get_user_model().objects.create_user(
            username="outsider", password="Outsider!Password734"
        )

        with self.assertRaises(PermissionDenied):
            start_cycle(user)

        self.assertEqual(Cycle.objects.count(), 0)

    def test_second_start_is_rejected_without_changing_existing_cycle(self):
        original = start_cycle(self.admin)
        original_started_at = original.started_at

        with self.assertRaises(ActiveCycleExists):
            start_cycle(self.admin)

        self.assertEqual(Cycle.objects.count(), 1)
        original.refresh_from_db()
        self.assertEqual(original.state, Cycle.State.OPEN)
        self.assertEqual(original.started_at, original_started_at)

    def test_database_rejects_a_second_active_cycle(self):
        Cycle.objects.create(team=self.team)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Cycle.objects.create(team=self.team)

    def test_invalid_state_is_rejected_by_database(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Cycle.objects.create(team=self.team, state="pending")

    def test_closed_cycle_allows_a_new_cycle(self):
        closed_at = timezone.now()
        Cycle.objects.create(
            team=self.team,
            state=Cycle.State.CLOSED,
            started_at=closed_at - timedelta(seconds=1),
            closed_at=closed_at,
        )

        new_cycle = start_cycle(self.admin)

        self.assertEqual(new_cycle.state, Cycle.State.OPEN)
        self.assertEqual(Cycle.objects.count(), 2)
