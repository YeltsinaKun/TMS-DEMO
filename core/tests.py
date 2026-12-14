from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class AuthAndHomeTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="demo",
            password="safe-demo-password",
        )

    def test_home_redirects_anonymous_users_to_login(self):
        response = self.client.get(reverse("home"))

        self.assertRedirects(
            response,
            f"{reverse('login')}?next={reverse('home')}",
        )

    def test_home_redirects_authenticated_users_to_shipment_import(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("home"))

        self.assertRedirects(response, reverse("documents:shipment_import"))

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
