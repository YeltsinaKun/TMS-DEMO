from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class DashboardTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="demo",
            password="safe-demo-password",
        )

    def test_dashboard_redirects_anonymous_users_to_login(self):
        response = self.client.get(reverse("dashboard"))

        self.assertRedirects(
            response,
            f"{reverse('login')}?next={reverse('dashboard')}",
        )

    def test_login_opens_the_sample_dashboard(self):
        response = self.client.post(
            reverse("login"),
            {
                "username": "demo",
                "password": "safe-demo-password",
                "next": reverse("dashboard"),
            },
        )

        self.assertRedirects(response, reverse("dashboard"))
        self.assertTrue(response.wsgi_request.user.is_authenticated)

    def test_htmx_activity_endpoint_returns_an_html_fragment(self):
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("dashboard_activity"),
            HTTP_HX_REQUEST="true",
        )

        self.assertContains(response, 'id="activity-panel"')
        self.assertContains(response, "Hoạt động gần đây")
