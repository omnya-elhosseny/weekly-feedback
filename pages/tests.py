from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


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
