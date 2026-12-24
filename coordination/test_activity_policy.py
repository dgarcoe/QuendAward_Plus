from django.contrib.auth.models import AnonymousUser
from django.test import TestCase
from django.urls import reverse

from .award_access import can_access, eligible_operators, visible_awards
from .models import Award, Operator


class ActivityPolicyTests(TestCase):
    def setUp(self):
        self.award = Award.objects.create(name='EG1PLAN')
        self.user = Operator.objects.create_user(username='EA1PLAN')

    def test_operator_lists_match_direct_access(self):
        manager = Operator.objects.create_user(username='EA1MAN')
        admin = Operator.objects.create_user(username='EA1ADMIN', is_coordinator=True)
        outsider = Operator.objects.create_user(username='EA1OUT')
        disabled = Operator.objects.create_user(
            username='EA1OFF', is_active=False, is_superuser=True
        )
        self.award.members.add(self.user)
        self.award.managers.add(manager)
        for restricted in (True, False):
            self.award.is_restricted = restricted
            self.award.save()
            allowed = [self.user, manager, admin]
            if not restricted:
                allowed.append(outsider)
            self.assertCountEqual(eligible_operators(self.award), allowed)
            for user in (self.user, manager, admin, outsider, disabled, AnonymousUser()):
                self.assertEqual(can_access(user, self.award), user in allowed)
                self.assertEqual(visible_awards(user).exists(), user in allowed)

    def test_legacy_plan_respects_compatibility_without_queries(self):
        self.award.allowed_bands = ['30m', '10m']
        self.award.allowed_modes = ['FM', 'CW']
        self.award.save()
        with self.assertNumQueries(0):
            plan = self.award.band_plan()
            self.assertEqual(plan['30m'], ['CW'])
            self.assertEqual(plan['10m'], ['CW', 'FM'])
            self.assertFalse(self.award.allows('30m', 'FM'))
            self.assertFalse(self.award.allows('40m', 'CW'))

    def test_poll_refreshes_after_only_cells_change(self):
        self.client.force_login(self.user)
        url = reverse('activity-state', args=[self.award.pk])
        self.award.allowed_slots = [['40m', 'CW'], ['20m', 'SSB']]
        self.award.save()
        before = self.client.get(url).json()
        query = {'revision': before['revision']}
        self.assertNotIn('html', self.client.get(url, query).json())
        self.award.allowed_slots = [['40m', 'SSB'], ['20m', 'CW']]
        self.award.save()
        after = self.client.get(url, query).json()
        self.assertNotEqual(before['revision'], after['revision'])
        self.assertNotEqual(before['html'], after['html'])
