import json
from uuid import uuid4

from django.test import TestCase, override_settings
from django.utils import timezone

from .models import Award, ExternalIdentity, Operator, Reservation


@override_settings(SCIM_TOKEN='a'*64, OIDC_ISSUER='https://auth.example/application/o/plus/')
class ProvisionTests(TestCase):
    url = '/scim/v2/Users'

    def setUp(self):
        self.data = dict(userName='ea1abc', externalId=str(uuid4()), active=True, is_staff=True)
        self.client.defaults['HTTP_AUTHORIZATION'] = 'Bearer ' + 'a'*64

    def send(self, method='post', suffix=''):
        return getattr(self.client, method)(self.url + suffix, json.dumps(self.data),
                                            content_type='application/scim+json', secure=True)

    def test_auth(self):
        self.client.defaults.clear()
        self.assertEqual(self.send().status_code, 401)
        with override_settings(SCIM_TOKEN=''):
            self.assertEqual(self.send().status_code, 404)

    def test_lifecycle(self):
        result = self.send()
        self.assertEqual(result.status_code, 201)
        suffix = '/' + result.json()['id']
        user = Operator.objects.get()
        self.assertFalse(user.has_usable_password() or user.is_staff or user.is_coordinator)
        self.assertEqual(ExternalIdentity.objects.get().subject, self.data['externalId'])
        self.assertEqual(self.send().json()['id'], str(ExternalIdentity.objects.get().pk))
        row = Reservation.objects.create(operator=user, award=Award.objects.create(name='EG1'),
            band='20m', mode='SSB', started_at=timezone.now())
        self.client.force_login(user)
        old_hash = user.get_session_auth_hash()
        self.data['active'] = False
        self.assertEqual(self.send('put', suffix).status_code, 200)
        row.refresh_from_db()
        user.refresh_from_db()
        self.assertIsNotNone(row.ended_at)
        self.assertFalse(user.is_active)
        self.data['active'] = True
        self.assertEqual(self.send('put', suffix).status_code, 200)
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertNotEqual(user.get_session_auth_hash(), old_hash)
        self.assertEqual(self.client.delete(self.url + suffix, secure=True).status_code, 204)
        self.assertFalse(Operator.objects.get().is_active)
        self.assertEqual(self.send().json()['id'], suffix[1:])

    def test_conflict_requires_verified_identity(self):
        user = Operator.objects.create_user(username='EA1ABC', password='local')
        self.assertEqual(self.send().status_code, 409)
        self.assertEqual(self.client.get(self.url, secure=True).json()['totalResults'], 0)
        ExternalIdentity.objects.create(operator=user, issuer='https://auth.example/application/o/plus/',
                                        subject=self.data['externalId'])
        self.assertEqual(self.send().status_code, 201)
        user.refresh_from_db()
        self.assertTrue(user.authentik_managed)
        self.assertFalse(user.has_usable_password())
        self.data['externalId'] = str(uuid4())
        self.assertEqual(self.send().status_code, 409)
        self.assertEqual(self.send('put', '/' + str(ExternalIdentity.objects.get().pk)).status_code, 404)

    def test_staff_protected(self):
        user = Operator.objects.create_user(username='EA1ABC', is_staff=True)
        ExternalIdentity.objects.create(operator=user, issuer='https://auth.example/application/o/plus/',
                                        subject=self.data['externalId'])
        self.assertEqual(self.send().status_code, 409)
        self.assertFalse(Operator.objects.get().authentik_managed)
