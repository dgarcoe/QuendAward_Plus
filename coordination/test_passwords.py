from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Operator, ExternalIdentity


@override_settings(LDAP_ISSUER='https://auth.example/authentik/', OIDC_ISSUER='')
class PasswordTests(TestCase):
    def setUp(self):
        self.user = Operator.objects.create_user(username='EA1TEST', authentik_managed=True)
        ExternalIdentity.objects.create(operator=self.user, issuer='https://auth.example/authentik/', subject='b'*64)
        self.client.force_login(self.user)
        cache.delete(f'password-change:{self.user.pk}')
        self.data = dict(old_password='old', new_password1='Quartz-392z!', new_password2='Quartz-392z!')
        self.url = reverse('settings')
        self.steps = [
            {'component': 'ak-stage-identification', 'password_fields': False},
            {'component': 'ak-stage-password'},
            {'component': 'xak-flow-redirect', 'final_redirect': True},
            {'user': {'uid': 'b'*64}},
            {'component': 'ak-stage-prompt', 'fields': [{'field_key': k} for k in ('password', 'password_repeat')]},
            {'component': 'xak-flow-redirect', 'final_redirect': True},
        ]

    @patch('coordination.passwords.requests.Session')
    def test_change(self, factory):
        self.assertContains(self.client.get(self.url), 'name="old_password"')
        session = factory.return_value.__enter__.return_value
        session.cookies = {}
        request = session.request
        request.return_value.status_code = 200
        request.return_value.json.side_effect = self.steps
        self.assertEqual(self.client.post(self.url, self.data).status_code, 302)
        self.assertEqual(request.call_args.args[1], 'https://auth.example/authentik/api/v3/flows/executor/default-password-change/')
        self.assertEqual(request.call_args.kwargs['json']['password'], self.data['new_password1'])
        self.user.refresh_from_db()
        self.assertFalse(self.user.has_usable_password())
        self.assertEqual(self.client.get(self.url).status_code, 200)

    @patch('coordination.passwords.exchange')
    def test_rejections(self, exchange):
        for index, result in [(2, {'component': 'ak-stage-password', 'response_errors': {'password': ['bad']}}),
                              (2, {'component': 'ak-stage-authenticator-validate'}),
                              (3, {'user': {'uid': 'c'*64}}),
                              (5, {'component': 'ak-stage-prompt', 'response_errors': {'password': ['bad']}})]:
            exchange.reset_mock()
            exchange.side_effect = self.steps[:index] + [result]
            response = self.client.post(self.url, self.data)
            self.assertTrue(response.context['form'].non_field_errors())
            self.assertEqual(exchange.call_count, index + 1)
            self.assertNotContains(response, self.data['new_password1'])

    @patch('coordination.passwords.exchange')
    def test_mismatch(self, exchange):
        self.client.post(self.url, dict(self.data, new_password2='different'))
        exchange.assert_not_called()
