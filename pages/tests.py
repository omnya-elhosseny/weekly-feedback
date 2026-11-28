from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from teams.models import Membership, Team


class HomePageLayoutTests(TestCase):
    def test_home_page_uses_the_shared_layout(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<main id=\"main-content\"", html=False)
        self.assertContains(response, "<h1>Weekly feedback</h1>", html=True)
        self.assertContains(response, "href=\"/static/css/site.css\"", html=False)
        self.assertContains(response, 'aria-current="page"', html=False)

    def test_anonymous_navigation_does_not_show_account_identity(self):
        response = self.client.get(reverse("home"))

        self.assertContains(response, "Home")
        self.assertNotContains(response, "Signed in as")
        self.assertNotContains(response, 'href="/feedback/"')

    def test_authenticated_navigation_shows_identity_without_unavailable_links(self):
        user = get_user_model().objects.create_user(
            username="member", password="a-secure-test-password"
        )
        self.client.force_login(user)

        response = self.client.get(reverse("home"))

        self.assertContains(response, "Signed in as member")
        self.assertNotContains(response, 'href="/feedback/"')
        self.assertNotContains(response, 'href="/admin/"')


class AuthenticationViewTests(TestCase):
    def setUp(self):
        team = Team.objects.create(name="Platform")
        self.user = get_user_model().objects.create_user(
            username="member", password="correct-test-password"
        )
        Membership.objects.create(
            team=team,
            user=self.user,
            role=Membership.Role.MEMBER,
        )

    def test_valid_credentials_open_the_authenticated_workspace(self):
        response = self.client.post(
            reverse("login"),
            {"username": "member", "password": "correct-test-password"},
        )

        self.assertRedirects(response, reverse("dashboard"))
        workspace = self.client.get(reverse("dashboard"))
        self.assertContains(workspace, "You are signed in to the team feedback workspace.")

    def test_invalid_credentials_use_the_same_error_and_never_echo_password(self):
        unknown_user_response = self.client.post(
            reverse("login"),
            {"username": "unknown", "password": "secret-not-to-echo"},
        )
        wrong_password_response = self.client.post(
            reverse("login"),
            {"username": "member", "password": "secret-not-to-echo"},
        )

        self.assertEqual(unknown_user_response.status_code, 200)
        self.assertEqual(wrong_password_response.status_code, 200)
        self.assertEqual(
            list(unknown_user_response.context["form"].non_field_errors()),
            list(wrong_password_response.context["form"].non_field_errors()),
        )
        self.assertNotContains(unknown_user_response, "secret-not-to-echo")
        self.assertNotContains(wrong_password_response, "secret-not-to-echo")

    def test_anonymous_workspace_request_redirects_to_login(self):
        response = self.client.get(reverse("dashboard"))

        self.assertRedirects(
            response,
            f"{reverse('login')}?next={reverse('dashboard')}",
        )

    def test_logout_is_post_only_and_ends_the_session(self):
        self.client.force_login(self.user)

        get_response = self.client.get(reverse("logout"))
        self.assertEqual(get_response.status_code, 405)
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 200)

        post_response = self.client.post(reverse("logout"))
        self.assertRedirects(post_response, reverse("login"))
        self.assertRedirects(
            self.client.get(reverse("dashboard")),
            f"{reverse('login')}?next={reverse('dashboard')}",
        )

    def test_logout_requires_csrf_token(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)

        denied = csrf_client.post(reverse("logout"))
        self.assertEqual(denied.status_code, 403)

        csrf_client.get(reverse("login"))
        csrf_token = csrf_client.cookies[settings.CSRF_COOKIE_NAME].value
        accepted = csrf_client.post(
            reverse("logout"), HTTP_X_CSRFTOKEN=csrf_token
        )

        self.assertRedirects(accepted, reverse("login"))
