from django.test import Client, TestCase
from django.urls import reverse
from .models import Operator, Award
from .dx_cluster import panel_context, SpotForm


class PreferencesTests(TestCase):
    def setUp(self):
        self.user = Operator.objects.create_user(username='EA1TEST')
        self.client.force_login(self.user)
        self.url = reverse('settings')

    def test_defaults(self):
        self.client.post(self.url, dict(section='operation', spotter='ea1test/p', comment='CQ DX'))
        self.client.post(
            self.url, dict(section='appearance', theme='light', size='large', sound='on')
        )
        self.user.refresh_from_db()
        award = Award.objects.create(name='EG40RKV')
        self.assertEqual(
            panel_context(self.user, award)['dx_form'].initial,
            dict(spotter='EA1TEST/P', comment='CQ DX', spotted=award.name),
        )
        self.assertContains(self.client.get(self.url), 'data-theme="light"')
        self.assertEqual(
            self.client.post(
                self.url, dict(section='operation', spotter='EA1T', comment='CQ\n')
            ).status_code,
            200,
        )
        self.assertIn('spotter', SpotForm({}).errors)

    def test_revoke_only_own_other_sessions(self):
        other, third, stranger = Client(), Client(), Client()
        other.force_login(self.user)
        third.force_login(self.user)
        stranger.force_login(Operator.objects.create_user(username='EA2TEST'))
        other.get(self.url, HTTP_USER_AGENT='Android Chrome/123')
        response = self.client.get(self.url)
        self.assertContains(response, 'Chrome')
        self.assertNotContains(response, other.session.session_key)
        for client in (self.client, stranger, other):
            self.client.post(
                self.url, dict(section='sessions', target=client.session['login_event'])
            )
        self.assertEqual(other.get(self.url).status_code, 302)
        self.assertEqual(third.get(self.url).status_code, 200)
        self.client.post(self.url, dict(section='sessions', target='others'))
        self.assertEqual(third.get(self.url).status_code, 302)
        self.assertEqual(stranger.get(self.url).status_code, 200)
        self.assertEqual(self.client.get(self.url).status_code, 200)
