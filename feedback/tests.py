from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse

from cycles.models import Cycle
from cycles.services import close_cycle, open_retrospective, start_cycle
from feedback.models import Feedback
from feedback.services import submit_feedback
from teams.models import Membership, Team


class FeedbackSubmissionTests(TestCase):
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
        self.cycle = start_cycle(self.admin)
        self.client.force_login(self.member)
        self.valid_data = {
            "start_text": "Begin pairing on complex work.",
            "stop_text": "",
            "continue_text": "Keep sharing useful reviews.",
        }

    def test_member_submits_entry_for_their_active_cycle(self):
        response = self.client.post(
            reverse("feedback_submission"),
            {
                **self.valid_data,
                "author": self.admin.pk,
                "cycle": self.cycle.pk + 50,
            },
        )

        self.assertRedirects(response, reverse("feedback_submission"))
        entry = Feedback.objects.get()
        self.assertEqual(entry.author, self.member)
        self.assertEqual(entry.cycle, self.cycle)
        self.assertEqual(entry.start_text, self.valid_data["start_text"])
        self.assertEqual(entry.stop_text, "")
        self.assertEqual(entry.continue_text, self.valid_data["continue_text"])

    def test_admin_can_submit_as_a_team_member(self):
        admin_client = Client()
        admin_client.force_login(self.admin)

        response = admin_client.post(
            reverse("feedback_submission"),
            {"start_text": "", "stop_text": "Stop this", "continue_text": ""},
        )

        self.assertRedirects(response, reverse("feedback_submission"))
        entry = Feedback.objects.get()
        self.assertEqual(entry.author, self.admin)
        self.assertEqual(entry.cycle, self.cycle)

    def test_all_blank_or_whitespace_categories_are_rejected(self):
        response = self.client.post(
            reverse("feedback_submission"),
            {"start_text": "  ", "stop_text": "", "continue_text": "\n "},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Enter feedback in at least one category.")
        self.assertEqual(Feedback.objects.count(), 0)

    def test_repeated_submission_does_not_create_a_second_entry(self):
        self.client.post(reverse("feedback_submission"), self.valid_data)
        original = Feedback.objects.get()

        response = self.client.post(
            reverse("feedback_submission"),
            {"start_text": "A second entry", "stop_text": "", "continue_text": ""},
        )

        self.assertRedirects(response, reverse("feedback_submission"))
        self.assertEqual(Feedback.objects.count(), 1)
        original.refresh_from_db()
        self.assertEqual(original.start_text, self.valid_data["start_text"])

    def test_member_can_submit_during_retrospective(self):
        open_retrospective(self.admin, self.cycle.pk)

        response = self.client.post(reverse("feedback_submission"), self.valid_data)

        self.assertRedirects(response, reverse("feedback_submission"))
        self.assertEqual(Feedback.objects.get().cycle.state, Cycle.State.RETROSPECTIVE)

    def test_no_active_cycle_rejects_submission(self):
        self.cycle.delete()

        response = self.client.post(
            reverse("feedback_submission"), self.valid_data
        )

        self.assertContains(response, "There is no active cycle accepting feedback.")
        self.assertEqual(Feedback.objects.count(), 0)

    def test_closed_cycle_rejects_submission(self):
        close_cycle(self.admin, self.cycle.pk)

        response = self.client.post(
            reverse("feedback_submission"), self.valid_data
        )

        self.assertContains(response, "There is no active cycle accepting feedback.")
        self.assertEqual(Feedback.objects.count(), 0)

    def test_other_members_feedback_is_not_exposed_before_retrospective(self):
        other_user = get_user_model().objects.create_user(
            username="other-member", password="Other!MemberPassword734"
        )
        Membership.objects.create(
            team=self.team,
            user=other_user,
            role=Membership.Role.MEMBER,
        )
        submit_feedback(
            other_user,
            self.cycle.pk,
            {
                "start_text": "Private note known only to its author",
                "stop_text": "",
                "continue_text": "",
            },
        )

        response = self.client.get(reverse("feedback_submission"))

        self.assertContains(response, "Share what the team should start, stop, and continue.")
        self.assertNotContains(response, "Private note known only to its author")
        self.assertNotContains(response, "other-member")
        self.assertNotContains(response, "submitted")

    def test_anonymous_user_is_redirected_and_nonmember_is_denied(self):
        anonymous_client = Client()
        anonymous_response = anonymous_client.get(reverse("feedback_submission"))
        self.assertEqual(anonymous_response.status_code, 302)

        outsider = get_user_model().objects.create_user(
            username="outsider", password="Outsider!Password734"
        )
        outsider_client = Client()
        outsider_client.force_login(outsider)
        self.assertEqual(
            outsider_client.get(reverse("feedback_submission")).status_code,
            403,
        )

    def test_database_allows_only_one_entry_per_author_and_cycle(self):
        self.client.post(reverse("feedback_submission"), self.valid_data)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Feedback.objects.create(
                    cycle=self.cycle,
                    author=self.member,
                    start_text="Duplicate entry",
                )

    def test_submission_post_requires_csrf(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.member)
        csrf_client.get(reverse("feedback_submission"))

        response = csrf_client.post(
            reverse("feedback_submission"), self.valid_data
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(Feedback.objects.count(), 0)
