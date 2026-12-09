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

    def test_invalid_password_does_not_create_a_session(self):
        response = self.client.post(
            reverse("login"),
            {
                "username": "demo",
                "password": "incorrect-password",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("login"))
        self.assertFalse(response.wsgi_request.user.is_authenticated)
        self.assertNotIn("_auth_user_id", self.client.session)
        login_response = self.client.get(response["Location"])
        self.assertContains(login_response, "Thông tin đăng nhập chưa đúng")

    def test_anonymous_htmx_activity_request_redirects_to_login(self):
        response = self.client.get(
            reverse("dashboard_activity"),
            HTTP_HX_REQUEST="true",
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response["Location"],
            f"{reverse('login')}?next={reverse('dashboard_activity')}",
        )
