import json

from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Award, Operator, SecurityEvent


class SecurityTests(TestCase):
    def setUp(self):
        self.admin = Operator.objects.create_user(username='EA1ADM', is_coordinator=True)
        self.user = Operator.objects.create_user(username='EA1TEST')
        self.url = reverse('operator-revoke', args=[self.user.pk])
        self.audit = reverse('control') + '?section=security'
        self.client.force_login(self.admin)

    def test_revoke_all_and_allow_new_login(self):
        browsers = [Client(), Client()]
        for browser in browsers:
            browser.force_login(self.user)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertEqual(self.client.post(self.url).status_code, 302)
        for browser in browsers:
            self.assertEqual(browser.get(reverse('dashboard')).status_code, 302)
        browsers[0].force_login(self.user)
        self.assertEqual(browsers[0].get(reverse('dashboard')).status_code, 200)
        event = SecurityEvent.objects.get(kind='revoke')
        self.assertEqual((event.actor, event.target), ('EA1ADM', 'EA1TEST'))
        self.assertContains(self.client.get(self.audit), 'EA1TEST')

    def test_permissions(self):
        for target in (self.admin, Operator.objects.create_user(username='TECH', is_staff=True)):
            self.assertEqual(
                self.client.post(reverse('operator-revoke', args=[target.pk])).status_code, 403
            )
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.audit).status_code, 403)
        self.assertEqual(self.client.post(self.url).status_code, 403)
        self.assertFalse(SecurityEvent.objects.filter(kind='revoke').exists())

    def test_idle_limit_and_polling(self):
        session = self.client.session
        previous = timezone.now().timestamp() - 300
        session['last_activity'] = previous
        session.save()
        self.client.get(reverse('notifications'))
        self.assertEqual(self.client.session['last_activity'], previous)
        with override_settings(SESSION_IDLE_SECONDS=200):
            self.assertEqual(self.client.get(self.audit).status_code, 302)
            self.assertNotIn('_auth_user_id', self.client.session)

    def test_absolute_limit(self):
        session = self.client.session
        session['started'] = timezone.now().timestamp() - 30000
        session.save()
        self.assertEqual(self.client.get(self.audit).status_code, 302)

    def test_failed_login(self):
        Client().post(
            reverse('login'), {'username': self.user.username, 'password': 'not-recorded'}
        )
        event = SecurityEvent.objects.get(kind='failed')
        self.assertEqual(event.target, self.user.username)
        self.assertNotIn('not-recorded', str(vars(event)))

    @override_settings(SCIM_TOKEN='a' * 64, LDAP_ISSUER='https://auth.example/')
    def test_scim_preserves_roles_and_tracks_writes(self):
        def sync(active):
            response = Client().post(
                '/scim/v2/Users',
                json.dumps(dict(userName='EA2ABC', externalId='b' * 64, active=active)),
                content_type='application/scim+json',
                HTTP_AUTHORIZATION='Bearer ' + 'a' * 64,
            )
            self.assertEqual(response.status_code, 201)

        sync(True)
        user = Operator.objects.get(username='EA2ABC')
        user.is_coordinator = True
        user.save()
        award = Award.objects.create(name='EG1A')
        award.managers.add(user)
        sync(False)
        sync(True)
        user.refresh_from_db()
        self.assertTrue(user.is_coordinator and user.is_active)
        self.assertTrue(award.managers.filter(pk=user.pk).exists())
        award.managers.clear()
        events = SecurityEvent.objects.filter(operator_id=user.pk)
        self.assertEqual(events.filter(kind='scim').count(), 3)
        for kind in ('created', 'disabled', 'enabled', 'granted', 'manager', 'unmanager'):
            self.assertTrue(events.filter(kind=kind).exists(), kind)
        self.assertEqual(events.get(kind='disabled').actor, 'SCIM')
        self.assertIsNotNone(self.client.get(self.audit).context['sync'])
