from time import time
from unittest.mock import patch

from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse

from .directory import DirectoryBackend, TechnicalBackend
from .identity_access import login_links, operator_links
from .models import ExternalIdentity, Operator

ISSUER = 'https://auth.example/'


@override_settings(LDAP_ISSUER=ISSUER)
class IdentityAccessTests(TestCase):
    def setUp(self):
        self.user = Operator.objects.create_user(username='EA1A', is_coordinator=True)
        self.link = ExternalIdentity.objects.create(operator=self.user, issuer=ISSUER, subject='a')

    def test_manual_oidc_link_and_managed_directory_account(self):
        self.assertTrue(login_links(ISSUER, managed_only=False).exists())
        self.assertFalse(login_links(ISSUER + 'other/', managed_only=False).exists())
        backend = DirectoryBackend()
        self.assertIsNone(backend.get_user(self.user.pk))
        self.user.authentik_managed = True
        self.user.save()
        with self.assertNumQueries(1):
            self.assertEqual(backend.get_user(self.user.pk), self.user)
        self.user.is_active = False
        self.user.save()
        self.assertIsNone(backend.get_user(self.user.pk))
        self.assertFalse(login_links(ISSUER, managed_only=False).exists())
        self.assertTrue(operator_links(ISSUER).exists())

    def test_technical_access_rechecked_on_session_restore(self):
        backend = TechnicalBackend()
        self.user.is_staff = True
        self.user.save()
        self.assertFalse(login_links(ISSUER, managed_only=False).exists())
        self.assertEqual(backend.get_user(self.user.pk), self.user)
        self.user.authentik_managed = True
        self.user.save()
        self.assertIsNone(backend.get_user(self.user.pk))
        self.assertIsNone(DirectoryBackend().get_user(self.user.pk))
        self.user.is_staff = False
        self.user.is_superuser = True
        self.user.save()
        self.assertFalse(operator_links(ISSUER).exists())

    @override_settings(
        LDAP_ISSUER='',
        OIDC_ISSUER=ISSUER,
        MIDDLEWARE=[*settings.MIDDLEWARE, 'coordination.oidc.IdentityMiddleware'],
    )
    @patch('coordination.oidc.client')
    def test_oidc_rechecks_operator_role(self, client):
        client.return_value.authorize_access_token.return_value = {
            'id_token': 'test',
            'userinfo': {'sub': 'a', 'iss': ISSUER, 'exp': int(time()) + 600},
        }
        callback = reverse('oidc-callback')
        self.assertEqual(self.client.get(callback).url, reverse('dashboard'))
        self.assertEqual(self.client.session['oidc_identity'], self.link.pk)
        self.user.is_staff = True
        self.user.save()
        self.client.get(reverse('dashboard'))
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertEqual(self.client.get(callback).url, reverse('login') + '?stopped=1')
        self.assertNotIn('_auth_user_id', self.client.session)
