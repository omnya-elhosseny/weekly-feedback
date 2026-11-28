from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.utils import timezone

from cycles.models import Cycle
from cycles.services import (
    ActiveCycleExists,
    InvalidCycleTransition,
    close_cycle,
    open_retrospective,
    start_cycle,
)
from cycles.scheduler import (
    _resolve_local_time,
    close_due_cycles,
    open_due_retrospectives,
    start_due_cycles,
)
from feedback.models import Feedback
from teams.models import Membership, Team, TeamSchedule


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


class CycleControlTests(TestCase):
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
        self.client.force_login(self.admin)

    def post_action(self, action, cycle=None):
        data = {"action": action}
        if cycle is not None:
            data["cycle_id"] = cycle.pk
        return self.client.post(reverse("cycle_controls"), data)

    def test_admin_page_shows_start_when_no_cycle_exists(self):
        response = self.client.get(reverse("cycle_controls"))

        self.assertContains(response, "No cycle has been started.")
        self.assertContains(response, "Start cycle")
        self.assertNotContains(response, "Open retrospective")
        self.assertNotContains(response, "Close cycle")

    def test_admin_starts_cycle_and_sees_only_valid_next_actions(self):
        response = self.post_action("start")

        self.assertRedirects(response, reverse("cycle_controls"))
        cycle = Cycle.objects.get()
        self.assertEqual(cycle.state, Cycle.State.OPEN)
        self.assertIsNotNone(cycle.started_at)

        page = self.client.get(reverse("cycle_controls"))
        self.assertContains(page, "Status: <strong>Open</strong>", html=True)
        self.assertContains(page, "Open retrospective")
        self.assertContains(page, "Close cycle")
        self.assertNotContains(page, "Start cycle")

    def test_admin_opens_retrospective_and_repeated_open_preserves_timestamp(self):
        cycle = start_cycle(self.admin)

        self.post_action("open_retrospective", cycle)
        cycle.refresh_from_db()
        original_timestamp = cycle.retrospective_opened_at
        self.assertEqual(cycle.state, Cycle.State.RETROSPECTIVE)
        self.assertIsNotNone(original_timestamp)

        repeated = self.post_action("open_retrospective", cycle)
        self.assertRedirects(repeated, reverse("cycle_controls"))
        cycle.refresh_from_db()
        self.assertEqual(cycle.state, Cycle.State.RETROSPECTIVE)
        self.assertEqual(cycle.retrospective_opened_at, original_timestamp)

        page = self.client.get(reverse("cycle_controls"))
        self.assertContains(page, "Status: <strong>Retrospective</strong>", html=True)
        self.assertNotContains(page, "Open retrospective")
        self.assertContains(page, "Close cycle")

    def test_admin_can_close_before_or_after_retrospective(self):
        never_opened = start_cycle(self.admin)
        self.post_action("close", never_opened)
        never_opened.refresh_from_db()
        self.assertEqual(never_opened.state, Cycle.State.CLOSED)
        self.assertIsNone(never_opened.retrospective_opened_at)
        self.assertIsNotNone(never_opened.closed_at)

        next_cycle = start_cycle(self.admin)
        self.post_action("open_retrospective", next_cycle)
        self.post_action("close", next_cycle)
        next_cycle.refresh_from_db()
        self.assertEqual(next_cycle.state, Cycle.State.CLOSED)
        self.assertLessEqual(
            next_cycle.retrospective_opened_at,
            next_cycle.closed_at,
        )

    def test_repeated_close_does_not_change_closed_timestamp(self):
        cycle = start_cycle(self.admin)
        self.post_action("close", cycle)
        cycle.refresh_from_db()
        original_timestamp = cycle.closed_at

        self.post_action("close", cycle)
        cycle.refresh_from_db()

        self.assertEqual(cycle.state, Cycle.State.CLOSED)
        self.assertEqual(cycle.closed_at, original_timestamp)

    def test_closed_state_shows_start_but_no_transition_actions(self):
        cycle = start_cycle(self.admin)
        close_cycle(self.admin, cycle.pk)

        response = self.client.get(reverse("cycle_controls"))

        self.assertContains(response, "Status: <strong>Closed</strong>", html=True)
        self.assertContains(response, "Start cycle")
        self.assertNotContains(response, "Open retrospective")
        self.assertNotContains(response, "Close cycle")

    def test_invalid_cycle_id_returns_not_found_without_changing_cycle(self):
        cycle = start_cycle(self.admin)

        response = self.post_action("close", Cycle(pk=cycle.pk + 100))

        self.assertEqual(response.status_code, 404)
        cycle.refresh_from_db()
        self.assertEqual(cycle.state, Cycle.State.OPEN)
        self.assertIsNone(cycle.closed_at)

    def test_invalid_action_does_not_start_a_cycle(self):
        response = self.post_action("delete")

        self.assertRedirects(response, reverse("cycle_controls"))
        self.assertEqual(Cycle.objects.count(), 0)

    def test_member_cannot_view_or_invoke_cycle_controls(self):
        cycle = start_cycle(self.admin)
        member_client = Client()
        member_client.force_login(self.member)

        self.assertEqual(member_client.get(reverse("cycle_controls")).status_code, 403)
        self.assertEqual(
            member_client.post(
                reverse("cycle_controls"),
                {"action": "close", "cycle_id": cycle.pk},
            ).status_code,
            403,
        )
        cycle.refresh_from_db()
        self.assertEqual(cycle.state, Cycle.State.OPEN)

    def test_anonymous_user_cannot_invoke_cycle_controls(self):
        anonymous_client = Client()

        response = anonymous_client.post(
            reverse("cycle_controls"), {"action": "start"}
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(Cycle.objects.count(), 0)

    def test_cycle_actions_require_csrf(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.admin)
        csrf_client.get(reverse("cycle_controls"))

        response = csrf_client.post(
            reverse("cycle_controls"), {"action": "start"}
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(Cycle.objects.count(), 0)

    def test_service_rejects_member_transition(self):
        cycle = start_cycle(self.admin)

        with self.assertRaises(PermissionDenied):
            open_retrospective(self.member, cycle.pk)
        with self.assertRaises(PermissionDenied):
            close_cycle(self.member, cycle.pk)

        cycle.refresh_from_db()
        self.assertEqual(cycle.state, Cycle.State.OPEN)


class CycleHistoryTests(TestCase):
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

    def closed_cycle_with_feedback(self):
        cycle = start_cycle(self.admin)
        entry = Feedback.objects.create(
            cycle=cycle,
            author=self.member,
            start_text="Preserved archived feedback",
            stop_text="Stop a noisy alert",
            continue_text="",
        )
        close_cycle(self.admin, cycle.pk)
        cycle.refresh_from_db()
        return cycle, entry

    def test_history_lists_closed_cycles_only_with_dates(self):
        closed_cycle, _ = self.closed_cycle_with_feedback()
        active_cycle = start_cycle(self.admin)

        response = self.client.get(reverse("cycle_history"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse("historical_board", args=[closed_cycle.pk]))
        self.assertContains(response, closed_cycle.closed_at.strftime("%Y"))
        self.assertNotContains(
            response, reverse("historical_board", args=[active_cycle.pk])
        )

    def test_admin_can_view_archived_feedback_as_read_only(self):
        cycle, entry = self.closed_cycle_with_feedback()

        response = self.client.get(reverse("historical_board", args=[cycle.pk]))

        self.assertContains(response, "Preserved archived feedback")
        self.assertContains(response, "Stop a noisy alert")
        self.assertContains(response, "member")
        self.assertEqual(entry.start_text, "Preserved archived feedback")
        self.assertNotContains(response, reverse("feedback_edit", args=[entry.pk]))
        self.assertNotContains(response, reverse("feedback_delete", args=[entry.pk]))

    def test_member_is_denied_history_and_historical_detail(self):
        cycle, _ = self.closed_cycle_with_feedback()
        self.client.force_login(self.member)

        self.assertEqual(self.client.get(reverse("cycle_history")).status_code, 403)
        detail = self.client.get(reverse("historical_board", args=[cycle.pk]))
        self.assertEqual(detail.status_code, 403)
        self.assertNotContains(detail, "Preserved archived feedback", status_code=403)

    def test_history_detail_rejects_active_or_other_team_cycle(self):
        active_cycle = start_cycle(self.admin)
        self.assertEqual(
            self.client.get(reverse("historical_board", args=[active_cycle.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse("historical_board", args=[active_cycle.pk + 100])).status_code,
            404,
        )


class ScheduledCycleTests(TestCase):
    def setUp(self):
        self.team = Team.objects.create(name="Platform")
        user_model = get_user_model()
        self.admin = user_model.objects.create_user(
            username="admin", password="Admin!StrongerPassword47"
        )
        Membership.objects.create(
            team=self.team, user=self.admin, role=Membership.Role.ADMIN
        )
        self.schedule = TeamSchedule.objects.create(
            team=self.team,
            cycle_start_time=time(9, 0),
            retrospective_open_time=time(15, 0),
            cycle_close_time=time(17, 0),
            timezone="Africa/Cairo",
        )
        self.week_start = date(2026, 4, 6)
        self.zone = ZoneInfo(self.schedule.timezone)

    def test_cycle_is_not_created_before_the_local_weekly_start(self):
        before_start = datetime(2026, 4, 6, 8, 59, tzinfo=self.zone)

        created = start_due_cycles(before_start)

        self.assertEqual(created, [])
        self.assertFalse(Cycle.objects.exists())

    def test_due_week_creates_one_cycle_at_scheduled_local_time(self):
        due_time = datetime(2026, 4, 6, 9, 0, tzinfo=self.zone)

        created = start_due_cycles(due_time)
        retried = start_due_cycles(due_time + timedelta(minutes=5))

        self.assertEqual(len(created), 1)
        self.assertEqual(retried, [])
        cycle = Cycle.objects.get()
        self.assertEqual(cycle.state, Cycle.State.OPEN)
        self.assertEqual(cycle.schedule_week, self.week_start)
        self.assertEqual(cycle.started_at, due_time)

    def test_delayed_run_catches_up_due_week_without_creating_a_future_week(self):
        delayed_run = datetime(2026, 4, 7, 12, 0, tzinfo=self.zone)

        created = start_due_cycles(delayed_run)

        self.assertEqual(len(created), 1)
        cycle = Cycle.objects.get()
        self.assertEqual(cycle.schedule_week, self.week_start)
        self.assertEqual(cycle.started_at, datetime(2026, 4, 6, 9, 0, tzinfo=self.zone))

    def test_scheduled_run_does_not_create_a_second_active_cycle(self):
        manual_cycle = start_cycle(self.admin)
        due_time = datetime(2026, 4, 6, 10, 0, tzinfo=self.zone)

        self.assertEqual(start_due_cycles(due_time), [])
        self.assertEqual(Cycle.objects.count(), 1)
        manual_cycle.refresh_from_db()
        self.assertEqual(manual_cycle.state, Cycle.State.OPEN)

    def test_generated_cycle_uses_existing_retrospective_and_close_transitions(self):
        due_time = datetime(2026, 4, 6, 9, 0, tzinfo=self.zone)
        cycle_id = start_due_cycles(due_time)[0]

        cycle = open_retrospective(self.admin, cycle_id)
        self.assertEqual(cycle.state, Cycle.State.RETROSPECTIVE)
        cycle = close_cycle(self.admin, cycle_id)
        self.assertEqual(cycle.state, Cycle.State.CLOSED)

    def test_dst_gap_moves_forward_and_ambiguous_time_uses_first_occurrence(self):
        new_york = ZoneInfo("America/New_York")
        nonexistent = _resolve_local_time(
            date(2026, 3, 8), time(2, 30), new_york
        )
        ambiguous = _resolve_local_time(
            date(2026, 11, 1), time(1, 30), new_york
        )

        self.assertEqual(nonexistent, datetime(2026, 3, 8, 3, 30, tzinfo=new_york))
        self.assertEqual(ambiguous.fold, 0)


class ScheduledRetrospectiveTests(TestCase):
    def setUp(self):
        self.team = Team.objects.create(name="Platform")
        user_model = get_user_model()
        self.admin = user_model.objects.create_user(
            username="admin", password="Admin!StrongerPassword47"
        )
        Membership.objects.create(
            team=self.team, user=self.admin, role=Membership.Role.ADMIN
        )
        self.schedule = TeamSchedule.objects.create(
            team=self.team,
            cycle_start_time=time(9, 0),
            retrospective_open_time=time(15, 0),
            cycle_close_time=time(17, 0),
            timezone="Africa/Cairo",
        )
        self.zone = ZoneInfo(self.schedule.timezone)
        self.week_start = date(2026, 4, 6)
        self.cycle = Cycle.objects.create(
            team=self.team,
            schedule_week=self.week_start,
            started_at=datetime(2026, 4, 6, 9, 0, tzinfo=self.zone),
        )

    def test_cycle_stays_open_before_configured_local_time(self):
        before_open = datetime(2026, 4, 6, 14, 59, tzinfo=self.zone)

        self.assertEqual(open_due_retrospectives(before_open), [])
        self.cycle.refresh_from_db()
        self.assertEqual(self.cycle.state, Cycle.State.OPEN)
        self.assertIsNone(self.cycle.retrospective_opened_at)

    def test_due_retrospective_opens_once_at_configured_local_time(self):
        due_time = datetime(2026, 4, 6, 15, 0, tzinfo=self.zone)

        opened = open_due_retrospectives(due_time)
        self.cycle.refresh_from_db()
        original_timestamp = self.cycle.retrospective_opened_at
        retried = open_due_retrospectives(due_time + timedelta(minutes=5))

        self.assertEqual(opened, [self.cycle.pk])
        self.assertEqual(retried, [])
        self.assertEqual(self.cycle.state, Cycle.State.RETROSPECTIVE)
        self.assertEqual(original_timestamp, due_time)
        self.cycle.refresh_from_db()
        self.assertEqual(self.cycle.retrospective_opened_at, original_timestamp)

    def test_delayed_run_opens_due_board_and_keeps_submit_before_view(self):
        delayed_run = datetime(2026, 4, 7, 10, 0, tzinfo=self.zone)
        opened = open_due_retrospectives(delayed_run)
        self.assertEqual(opened, [self.cycle.pk])

        client = Client()
        client.force_login(self.admin)
        response = client.get(reverse("retrospective_board", args=[self.cycle.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Submit your feedback to view the team’s retrospective board.")

    def test_manually_created_cycle_is_not_changed_by_recurring_schedule(self):
        close_cycle(self.admin, self.cycle.pk)
        manual_cycle = Cycle.objects.create(team=self.team)
        due_time = datetime(2026, 4, 6, 16, 0, tzinfo=self.zone)

        self.assertEqual(open_due_retrospectives(due_time), [])
        manual_cycle.refresh_from_db()
        self.assertEqual(manual_cycle.state, Cycle.State.OPEN)


class ScheduledCycleClosureTests(TestCase):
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
        self.schedule = TeamSchedule.objects.create(
            team=self.team,
            cycle_start_time=time(9, 0),
            retrospective_open_time=time(15, 0),
            cycle_close_time=time(17, 0),
            timezone="Africa/Cairo",
        )
        self.zone = ZoneInfo(self.schedule.timezone)
        self.cycle = Cycle.objects.create(
            team=self.team,
            schedule_week=date(2026, 4, 6),
            started_at=datetime(2026, 4, 6, 9, 0, tzinfo=self.zone),
        )

    def test_cycle_remains_open_before_configured_close_time(self):
        before_close = datetime(2026, 4, 6, 16, 59, tzinfo=self.zone)

        self.assertEqual(close_due_cycles(before_close), [])
        self.cycle.refresh_from_db()
        self.assertEqual(self.cycle.state, Cycle.State.OPEN)
        self.assertIsNone(self.cycle.closed_at)

    def test_due_close_works_without_retrospective_and_retry_preserves_timestamp(self):
        due_time = datetime(2026, 4, 6, 17, 0, tzinfo=self.zone)

        closed = close_due_cycles(due_time)
        self.cycle.refresh_from_db()
        original_timestamp = self.cycle.closed_at
        retried = close_due_cycles(due_time + timedelta(minutes=5))

        self.assertEqual(closed, [self.cycle.pk])
        self.assertEqual(retried, [])
        self.assertEqual(self.cycle.state, Cycle.State.CLOSED)
        self.assertIsNone(self.cycle.retrospective_opened_at)
        self.assertEqual(original_timestamp, due_time)
        self.cycle.refresh_from_db()
        self.assertEqual(self.cycle.closed_at, original_timestamp)

    def test_delayed_close_archives_feedback_and_rejects_all_changes(self):
        entry = Feedback.objects.create(
            cycle=self.cycle,
            author=self.member,
            start_text="Read-only after scheduled close",
        )
        close_due_cycles(datetime(2026, 4, 7, 10, 0, tzinfo=self.zone))

        member_client = Client()
        member_client.force_login(self.member)
        response = member_client.post(
            reverse("feedback_submission"),
            {"start_text": "Late submission", "stop_text": "", "continue_text": ""},
        )

        self.assertContains(response, "There is no active cycle accepting feedback.")
        self.assertEqual(member_client.get(reverse("feedback_edit", args=[entry.pk])).status_code, 404)
        self.assertEqual(member_client.post(reverse("feedback_delete", args=[entry.pk])).status_code, 404)
        self.cycle.refresh_from_db()
        entry.refresh_from_db()
        self.assertEqual(self.cycle.state, Cycle.State.CLOSED)
        self.assertEqual(entry.start_text, "Read-only after scheduled close")
        self.assertEqual(Feedback.objects.count(), 1)
        admin_client = Client()
        admin_client.force_login(self.admin)
        history = admin_client.get(reverse("cycle_history"))
        self.assertContains(
            history, reverse("historical_board", args=[self.cycle.pk])
        )
