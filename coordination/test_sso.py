from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Operator


@override_settings(OIDC_ISSUER="https://auth.example/application/o/plus/")
class SingleSignOnTests(TestCase):
    def test_password_login_disabled(self):
        page = self.client.get(reverse("login"))
        self.assertRedirects(page, reverse('oidc-start'), fetch_redirect_response=False)
        page = self.client.get(reverse("login") + "?stopped=1")
        self.assertContains(page, reverse("oidc-start"))
        self.assertNotContains(page, 'name="password"')
        self.assertEqual(self.client.post(reverse("login"), {}).status_code, 403)

    @override_settings(MIDDLEWARE=[*settings.MIDDLEWARE, "coordination.oidc.IdentityMiddleware"])
    def test_technical_session_isolated(self):
        user = Operator.objects.create_superuser(username="TECH", password="test")
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 302)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_no_local_provisioning(self):
        user = Operator.objects.create_superuser(username="TECH", password="test")
        self.client.force_login(user)
        self.assertEqual(self.client.post(reverse("control"), {}).status_code, 403)
        self.assertEqual(self.client.get(reverse("operator-password", args=[user.pk])).status_code, 403)
