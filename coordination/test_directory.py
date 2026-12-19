import json
from unittest.mock import patch

from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Operator


@override_settings(LDAP_ISSUER='https://auth.example/', SCIM_TOKEN='a'*64,
    AUTHENTICATION_BACKENDS=['coordination.directory.DirectoryBackend',
                             'coordination.directory.TechnicalBackend'],
    MIDDLEWARE=[*settings.MIDDLEWARE, 'coordination.directory.TechnicalSessionMiddleware'])
class DirectoryTests(TestCase):
    def provision(self, active=True):
        return self.client.post('/scim/v2/Users', json.dumps(dict(
            userName='EA1TEST', externalId='b'*64, active=active)),
            content_type='application/scim+json', HTTP_AUTHORIZATION='Bearer ' + 'a'*64)

    @patch('coordination.directory.Connection')
    @override_settings(LDAP_CA=None)
    def test_scim_login_and_disable(self, connect):
        self.assertEqual(self.provision().status_code, 201)
        conn = connect.return_value
        entry = conn.entries = [connect.return_value]
        entry[0]['uid'].values = ['b'*64]
        entry[0]['ak-active'].value = 'true'
        page = self.client.get(reverse('login'))
        self.assertContains(page, 'name="password"')
        self.assertNotContains(page, reverse('oidc-start'))
        credentials = dict(username='ea1test', password='test')
        conn.bind.return_value = False
        self.assertEqual(self.client.post(reverse('login'), credentials).status_code, 200)
        conn.bind.return_value = True
        entry[0]['uid'].values = ['c'*64]
        self.assertEqual(self.client.post(reverse('login'), credentials).status_code, 200)
        entry[0]['uid'].values = ['b'*64]
        self.assertEqual(self.client.post(reverse('login'), credentials).status_code, 302)
        self.assertIn('_auth_user_id', self.client.session)
        self.assertEqual(self.provision(False).status_code, 201)
        self.assertEqual(self.client.get(reverse('dashboard')).status_code, 302)

    def test_no_local_fallback(self):
        Operator.objects.create_superuser(username='ADMIN', password='local')
        data = dict(username='ADMIN', password='local')
        self.assertEqual(self.client.post(reverse('login'), data).status_code, 200)
        self.assertEqual(self.client.post(reverse('admin:login'), data).status_code, 302)
        self.assertEqual(self.client.get(reverse('admin:index')).status_code, 200)
        self.assertEqual(self.client.get(reverse('dashboard')).status_code, 302)
