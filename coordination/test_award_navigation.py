from datetime import date

from django.test import TestCase
from django.urls import reverse

from .models import Award, Operator


class AwardNavigationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = Operator.objects.create(username='EA1ADMIN', is_coordinator=True)
        cls.manager = Operator.objects.create(username='EA1MGR')
        cls.current = Award.objects.create(name='EG1NOW')
        cls.old = Award.objects.create(name='EG1OLD', end_date=date(2020, 1, 1))
        cls.old.managers.add(cls.manager)

    def test_creation_is_separate_from_directory(self):
        self.client.force_login(self.admin)
        url = reverse('manage-awards')
        directory = self.client.get(url)
        self.assertContains(directory, reverse('manage-award', args=[self.current.pk]))
        self.assertNotContains(directory, 'class="management-form"')
        self.assertContains(self.client.get(url, {'new': '1'}), 'class="management-form"')
        previous = self.client.get(url, {'show': 'previous'})
        self.assertContains(previous, reverse('qso-log', args=[self.old.pk]) + '?from=manage')

    def test_return_to_previous_group_and_switch_back(self):
        self.client.force_login(self.admin)
        self.client.get(reverse('manage-award', args=[self.old.pk]))
        url = reverse('manage-awards')
        self.assertEqual(self.client.get(url).context['items'], [self.old])
        current = self.client.get(url, {'show': 'current'})
        self.assertEqual(current.context['items'], [self.current])

    def test_manager_sees_only_managed_entries(self):
        self.client.force_login(self.manager)
        url = reverse('manage-awards')
        directory = self.client.get(url)
        self.assertEqual(directory.context['items'], [self.old])
        self.assertEqual(self.client.get(url, {'new': '1'}).status_code, 403)

    def test_closed_selection_and_management_links_survive_navigation(self):
        self.client.force_login(self.manager)
        pk = self.old.pk
        self.client.get(reverse('manage-award', args=[pk]))
        other = self.client.get(reverse('announcements'))
        self.assertEqual(other.context['navigation_award'], self.old)
        for route in ['statistics', 'qso-log']:
            response = self.client.get(reverse(route, args=[pk]), {'from': 'manage'})
            self.assertTrue(response.context['in_management'])
            rail = response.content.decode().split('<aside id="rail">')[1].split('</aside>')[0]
            for target in ['statistics', 'qso-log']:
                self.assertIn(reverse(target, args=[pk]) + '?from=manage', rail)
            self.assertIn('aria-current="page" href="' + reverse('manage-awards') + '"', rail)
