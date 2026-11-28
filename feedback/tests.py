from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse

from cycles.models import Cycle
from cycles.services import close_cycle, open_retrospective, start_cycle
from feedback.models import Feedback
from feedback.queries import can_view_shared_board, personal_feedback_queryset
from feedback.services import (
    FeedbackUnavailable,
    delete_feedback,
    edit_feedback,
    submit_feedback,
)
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


class FeedbackEditAndDeleteTests(TestCase):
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
        self.owner = user_model.objects.create_user(
            username="owner", password="Owner!Password734"
        )
        Membership.objects.create(
            team=self.team,
            user=self.owner,
            role=Membership.Role.MEMBER,
        )
        self.other = user_model.objects.create_user(
            username="other", password="Other!Password734"
        )
        Membership.objects.create(
            team=self.team,
            user=self.other,
            role=Membership.Role.MEMBER,
        )
        self.cycle = start_cycle(self.admin)
        self.entry = Feedback.objects.create(
            cycle=self.cycle,
            author=self.owner,
            start_text="Original start",
            stop_text="Original stop",
            continue_text="Original continue",
        )
        self.client.force_login(self.owner)
        self.updated_data = {
            "start_text": "Updated start",
            "stop_text": "",
            "continue_text": "Updated continue",
        }

    def url(self, name, owner_entry=None):
        return reverse(name, args=[(owner_entry or self.entry).pk])

    def test_owner_can_edit_entry_while_cycle_is_open(self):
        response = self.client.post(
            self.url("feedback_edit"),
            {**self.updated_data, "author": self.other.pk},
        )

        self.assertRedirects(response, reverse("feedback_submission"))
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.author, self.owner)
        self.assertEqual(self.entry.start_text, "Updated start")
        self.assertEqual(self.entry.stop_text, "")
        self.assertEqual(self.entry.continue_text, "Updated continue")

    def test_owner_can_edit_entry_during_retrospective(self):
        open_retrospective(self.admin, self.cycle.pk)

        response = self.client.post(
            self.url("feedback_edit"), self.updated_data
        )

        self.assertRedirects(response, reverse("feedback_submission"))
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.start_text, "Updated start")

    def test_owner_can_delete_entry_during_retrospective(self):
        open_retrospective(self.admin, self.cycle.pk)

        response = self.client.post(self.url("feedback_delete"))

        self.assertRedirects(response, reverse("feedback_submission"))
        self.assertFalse(Feedback.objects.filter(pk=self.entry.pk).exists())

    def test_editing_all_blank_feedback_is_rejected_without_changing_entry(self):
        response = self.client.post(
            self.url("feedback_edit"),
            {"start_text": " ", "stop_text": "", "continue_text": "\n"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Enter feedback in at least one category.")
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.start_text, "Original start")

    def test_other_member_cannot_view_or_change_entry(self):
        self.client.force_login(self.other)

        for url in (self.url("feedback_edit"), self.url("feedback_delete")):
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(self.client.post(url).status_code, 404)

        self.entry.refresh_from_db()
        self.assertEqual(self.entry.start_text, "Original start")
        self.assertEqual(Feedback.objects.count(), 1)

    def test_edit_page_does_not_expose_other_members_feedback_before_retrospective(self):
        Feedback.objects.create(
            cycle=self.cycle,
            author=self.other,
            start_text="Private feedback from another member",
        )

        response = self.client.get(self.url("feedback_edit"))

        self.assertContains(response, "Original start")
        self.assertNotContains(response, "Private feedback from another member")
        self.assertNotContains(response, "other")

    def test_member_without_entry_cannot_edit_or_delete_another_entry(self):
        self.client.force_login(self.other)
        nonexistent_entry_url = reverse("feedback_edit", args=[self.entry.pk + 100])
        nonexistent_delete_url = reverse("feedback_delete", args=[self.entry.pk + 100])

        self.assertEqual(self.client.get(nonexistent_entry_url).status_code, 404)
        self.assertEqual(self.client.post(nonexistent_delete_url).status_code, 404)
        self.assertEqual(Feedback.objects.count(), 1)

    def test_closed_cycle_rejects_edit_and_delete_without_changing_entry(self):
        close_cycle(self.admin, self.cycle.pk)

        for url in (self.url("feedback_edit"), self.url("feedback_delete")):
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(self.client.post(url).status_code, 404)

        self.entry.refresh_from_db()
        self.assertEqual(self.entry.start_text, "Original start")
        self.assertEqual(Feedback.objects.count(), 1)

    def test_delete_requires_confirmation_and_preserves_entry_until_post(self):
        confirmation = self.client.get(self.url("feedback_delete"))
        self.assertEqual(confirmation.status_code, 200)
        self.assertTrue(Feedback.objects.filter(pk=self.entry.pk).exists())

        response = self.client.post(self.url("feedback_delete"))

        self.assertRedirects(response, reverse("feedback_submission"))
        self.assertFalse(Feedback.objects.filter(pk=self.entry.pk).exists())

    def test_closed_cycle_service_rejects_edit_and_delete(self):
        close_cycle(self.admin, self.cycle.pk)

        with self.assertRaises(FeedbackUnavailable):
            edit_feedback(self.owner, self.entry.pk, self.updated_data)
        with self.assertRaises(FeedbackUnavailable):
            delete_feedback(self.owner, self.entry.pk)

        self.entry.refresh_from_db()
        self.assertEqual(self.entry.start_text, "Original start")


class RetrospectiveBoardTests(TestCase):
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
        self.other_member = user_model.objects.create_user(
            username="other-member", password="Other!MemberPassword734"
        )
        Membership.objects.create(
            team=self.team,
            user=self.other_member,
            role=Membership.Role.MEMBER,
        )
        self.cycle = start_cycle(self.admin)
        self.client.force_login(self.member)

    def board_url(self, cycle=None):
        return reverse(
            "retrospective_board",
            args=[(cycle or self.cycle).pk],
        )

    def test_board_is_unavailable_before_admin_opens_retrospective(self):
        Feedback.objects.create(
            cycle=self.cycle,
            author=self.other_member,
            start_text="Hidden before opening",
        )

        response = self.client.get(self.board_url())

        self.assertEqual(response.status_code, 404)
        self.assertNotContains(response, "Hidden before opening", status_code=404)

    def test_member_without_submission_gets_submit_path_but_no_board_data(self):
        open_retrospective(self.admin, self.cycle.pk)
        Feedback.objects.create(
            cycle=self.cycle,
            author=self.other_member,
            start_text="Only visible after your own submission",
        )

        response = self.client.get(self.board_url())

        self.assertContains(response, "Submit your feedback to view the team’s retrospective board.")
        self.assertContains(response, reverse("feedback_submission"))
        self.assertNotContains(response, "Only visible after your own submission")
        self.assertNotContains(response, "other-member")

    def test_member_with_submission_sees_categories_and_authors(self):
        open_retrospective(self.admin, self.cycle.pk)
        Feedback.objects.create(
            cycle=self.cycle,
            author=self.member,
            start_text="Member start",
            stop_text="",
            continue_text="Member continue",
        )
        Feedback.objects.create(
            cycle=self.cycle,
            author=self.other_member,
            start_text="Other member start",
            stop_text="Other member stop",
            continue_text="",
        )

        response = self.client.get(self.board_url())

        self.assertContains(response, "Start")
        self.assertContains(response, "Stop")
        self.assertContains(response, "Continue")
        self.assertContains(response, "Member start")
        self.assertContains(response, "Other member start")
        self.assertContains(response, "Other member stop")
        self.assertContains(response, "member")
        self.assertContains(response, "other-member")
        self.assertNotContains(response, "Submit your feedback to view")

    def test_empty_categories_are_not_rendered_as_sections(self):
        open_retrospective(self.admin, self.cycle.pk)
        Feedback.objects.create(
            cycle=self.cycle,
            author=self.member,
            start_text="A start item",
            stop_text="",
            continue_text="",
        )

        response = self.client.get(self.board_url())

        self.assertContains(response, "Start")
        self.assertNotContains(response, "Stop")
        self.assertNotContains(response, "Continue")

    def test_administrator_must_submit_before_viewing_others_feedback(self):
        open_retrospective(self.admin, self.cycle.pk)
        Feedback.objects.create(
            cycle=self.cycle,
            author=self.member,
            start_text="Member-only until admin submits",
        )
        admin_client = Client()
        admin_client.force_login(self.admin)

        blocked = admin_client.get(self.board_url())
        self.assertContains(blocked, "Submit your feedback to view the team’s retrospective board.")
        self.assertNotContains(blocked, "Member-only until admin submits")

        Feedback.objects.create(
            cycle=self.cycle,
            author=self.admin,
            stop_text="Admin submission",
        )
        allowed = admin_client.get(self.board_url())
        self.assertContains(allowed, "Member-only until admin submits")
        self.assertContains(allowed, "Admin submission")

    def test_member_cannot_access_closed_or_another_cycle_board(self):
        close_cycle(self.admin, self.cycle.pk)
        closed_cycle_url = self.board_url()
        next_cycle = start_cycle(self.admin)

        self.assertEqual(self.client.get(closed_cycle_url).status_code, 404)
        self.assertEqual(self.client.get(self.board_url(next_cycle)).status_code, 404)
        self.assertEqual(
            self.client.get(reverse("retrospective_board", args=[9999])).status_code,
            404,
        )

    def test_anonymous_and_nonmembers_cannot_access_board(self):
        open_retrospective(self.admin, self.cycle.pk)
        anonymous = Client()
        self.assertEqual(anonymous.get(self.board_url()).status_code, 302)

        outsider = get_user_model().objects.create_user(
            username="outsider", password="Outsider!Password734"
        )
        outsider_client = Client()
        outsider_client.force_login(outsider)
        self.assertEqual(outsider_client.get(self.board_url()).status_code, 403)


class FeedbackPrivacyPolicyTests(TestCase):
    def setUp(self):
        self.team = Team.objects.create(name="Platform")
        user_model = get_user_model()
        self.admin = user_model.objects.create_user(
            username="admin", password="Admin!StrongerPassword47"
        )
        self.admin_membership = Membership.objects.create(
            team=self.team, user=self.admin, role=Membership.Role.ADMIN
        )
        self.member = user_model.objects.create_user(
            username="member", password="Member!Password734"
        )
        self.member_membership = Membership.objects.create(
            team=self.team, user=self.member, role=Membership.Role.MEMBER
        )
        self.cycle = start_cycle(self.admin)
        self.member_entry = Feedback.objects.create(
            cycle=self.cycle, author=self.member, start_text="Private member note"
        )

    def test_personal_feedback_query_scopes_to_author_and_team(self):
        self.assertQuerySetEqual(
            personal_feedback_queryset(self.member, self.member_membership),
            [self.member_entry],
        )
        self.assertFalse(
            personal_feedback_queryset(self.admin, self.admin_membership).exists()
        )

    def test_shared_board_policy_requires_retrospective_and_own_submission(self):
        self.assertFalse(
            can_view_shared_board(self.member, self.member_membership, self.cycle)
        )
        self.assertFalse(
            can_view_shared_board(self.admin, self.admin_membership, self.cycle)
        )

        open_retrospective(self.admin, self.cycle.pk)
        self.cycle.refresh_from_db()
        self.assertTrue(
            can_view_shared_board(self.member, self.member_membership, self.cycle)
        )
        self.assertFalse(
            can_view_shared_board(self.admin, self.admin_membership, self.cycle)
        )

        Feedback.objects.create(
            cycle=self.cycle, author=self.admin, stop_text="Admin note"
        )
        self.assertTrue(
            can_view_shared_board(self.admin, self.admin_membership, self.cycle)
        )

    def test_admin_has_same_pre_retrospective_feedback_privacy_as_member(self):
        admin_client = Client()
        admin_client.force_login(self.admin)

        response = admin_client.get(reverse("feedback_submission"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Private member note")
        self.assertNotContains(response, "member")
        self.assertEqual(
            admin_client.get(reverse("feedback_edit", args=[self.member_entry.pk])).status_code,
            404,
        )
        self.assertEqual(
            admin_client.get(reverse("feedback_delete", args=[self.member_entry.pk])).status_code,
            404,
        )
