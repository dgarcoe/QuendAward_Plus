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

    def test_log_tabs_only_offer_contacts_and_imports(self):
        self.client.force_login(self.admin)
        url = reverse('qso-log', args=[self.current.pk])
        for view in ('contacts', 'manage'):
            response = self.client.get(url, {'view': view, 'from': 'manage'})
            tabs = response.content.decode().split('class="tabs log-tabs"', 1)[1].split('</nav>', 1)[0]
            self.assertIn('view=contacts', tabs)
            self.assertIn('view=manage', tabs)
            self.assertNotIn('view=stats', tabs)
            self.assertContains(response, reverse('statistics', args=[self.current.pk]))

    def test_summary_is_read_only_and_manager_scoped(self):
        self.client.force_login(self.manager)
        url = reverse('manage-award', args=[self.old.pk])
        response = self.client.get(url, {'summary': '1'})
        self.assertTemplateUsed(response, 'coordination/award_summary.html')
        self.assertEqual(response.context['totals']['contacts'], 0)
        self.assertNotContains(response, 'class="management-form"')
        other = reverse('manage-award', args=[self.current.pk])
        self.assertEqual(self.client.get(other, {'summary': '1'}).status_code, 403)

    def test_statistics_sections_preserve_management(self):
        self.client.force_login(self.manager)
        for route, params in [('statistics', {}), ('statistics', {'reports': '1'}),
                              ('qso-log', {'view': 'stats'})]:
            response = self.client.get(reverse(route, args=[self.old.pk]), dict(params, **{'from': 'manage'}))
            self.assertTemplateUsed(response, 'coordination/stats_nav.html')
            self.assertTrue(response.context['in_management'])
            self.assertEqual(response.context['tab'], 'stats')
            self.assertNotContains(response, 'reports=1')
            self.assertContains(response, 'view=stats&amp;from=manage')

    def test_summary_and_contact_exports_with_data(self):
        from uuid import uuid4
        from .models import QSO, QSLCard

        self.client.force_login(self.admin)
        QSLCard.objects.create(award=self.current, enabled=True)
        for hour in (10, 11):
            QSO.objects.create(award=self.current, operator=self.admin, call='EA1ABC',
                               band='20m', mode='SSB', batch_id=uuid4(),
                               qso_date=date(2026, 12, 31), time_on=f'{hour}:00')
        pk = self.current.pk
        response = self.client.get(reverse('manage-award', args=[pk]), {'summary': '1'})
        self.assertEqual(response.context['totals'], {'contacts': 2, 'stations': 1, 'operators': 1})
        self.assertTrue(response.context['qsl_url'])
        response = self.client.get(reverse('qso-log', args=[pk]), {'view': 'stats', 'exports': '1'})
        self.assertContains(response, 'data-save="pdf"')
        self.assertContains(response, 'id="reports" class="outlined" open')

    def test_quality_filters_preserve_duplicates_and_export_scope(self):
        from uuid import uuid4
        from .models import QSO

        self.current.duplicate_rule = 'once'
        self.current.save(update_fields=['duplicate_rule'])
        for hour, frequency, owner in [(10, '14.1', self.admin), (11, '7.1', self.manager),
                                       (12, None, self.manager), (13, '28.1', self.admin)]:
            QSO.objects.create(award=self.current, operator=owner, call='EA1ABC',
                               band='20m', mode='SSB', batch_id=uuid4(), frequency=frequency,
                               qso_date=date(2026, 12, 31), time_on=f'{hour}:00')
        self.client.force_login(self.manager)
        url = reverse('qso-log', args=[self.current.pk])
        page = self.client.get(url)
        self.assertEqual(page.context['duplicate_count'], 3)
        self.assertEqual(page.context['mismatch_count'], 2)
        self.assertEqual(page.context['missing_frequency_count'], 1)
        self.assertEqual(self.client.get(url, {'quality': 'missing'}).context['qso_count'], 1)
        filters = {'quality': 'mismatch', 'qso_status': 'duplicate'}
        page = self.client.get(url, filters)
        self.assertEqual(page.context['qso_count'], 2)
        self.assertEqual(page.context['export_count'], 1)
        adif = self.client.get(reverse('qso-export', args=[self.current.pk]), filters)
        self.assertEqual(adif.content.count(b'<eor>'), 1)
        self.assertIn(b'7.100000', adif.content)

    def test_upload_summary_excludes_pending_and_other_operators(self):
        from uuid import uuid4
        from .models import QSOUploadBatch, QSOImportJob

        for owner in (self.manager, self.admin, self.manager):
            batch = QSOUploadBatch.objects.create(
                award=self.current, operator=owner, token=uuid4(), filename='example.adi',
                inserted=8, duplicates=2, invalid=1,
            )
        QSOImportJob.objects.create(batch=batch, payload=b'x', size=1)
        for user, n in [(self.admin, 2), (self.manager, 1)]:
            self.client.force_login(user)
            page = self.client.get(reverse('qso-log', args=[self.current.pk]), {'view': 'manage'})
            self.assertContains(page, 'Subir ADIF')
            self.assertEqual(page.context['upload_totals'], {
                'files': n, 'imported': 8*n, 'skipped': 2*n, 'invalid': n,
            })
