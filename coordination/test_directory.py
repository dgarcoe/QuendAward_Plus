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

    @override_settings(FORCE_SCRIPT_NAME='/quendaward', CSRF_COOKIE_PATH='/quendaward/',
                       SESSION_COOKIE_PATH='/quendaward/')
    async def test_proxy_login_paths(self):
        from urllib.parse import parse_qs, urlsplit
        from django.test import AsyncClient
        from django.urls import get_script_prefix, set_script_prefix

        await Operator.objects.acreate_superuser(username='ADMIN', password='local')
        client = AsyncClient(enforce_csrf_checks=True)
        previous = get_script_prefix()
        set_script_prefix('/quendaward')
        self.addCleanup(set_script_prefix, previous)
        # Nginx strips the public prefix before forwarding to Uvicorn.
        response = await client.get('/admin/', secure=True)
        login = urlsplit(response.url)
        self.assertEqual(login.path, '/quendaward/admin/login/')
        page = await client.get('/admin/login/?' + login.query, secure=True)
        self.assertContains(page, 'action="/quendaward/admin/login/?')
        target = parse_qs(login.query)['next'][0]
        self.assertEqual(target, '/quendaward/admin/')
        result = await client.post('/admin/login/', {
            'username': 'ADMIN', 'password': 'local', 'next': target,
            'csrfmiddlewaretoken': client.cookies[settings.CSRF_COOKIE_NAME].value,
        }, secure=True, headers={'origin': 'https://testserver'})
        self.assertEqual(result.status_code, 302)
        self.assertEqual(result.url, target)
        self.assertEqual((await client.get('/admin/', secure=True)).status_code, 200)
        operator = await client.get('/', secure=True)
        self.assertEqual(parse_qs(urlsplit(operator.url).query)['next'], ['/quendaward/'])
