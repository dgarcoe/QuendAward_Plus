from datetime import date, time
from uuid import uuid4

from django.test import TestCase
from django.urls import reverse

from .models import Award, Diploma, DiplomaIssue, Operator, QSO, QSLCard


class DiplomaTests(TestCase):
    def setUp(self):
        self.award = Award.objects.create(name='EG40RKV', is_restricted=True)
        self.user = Operator.objects.create_user(username='EA1TEST')
        self.other = Operator.objects.create_user(username='EA2TEST')
        self.award.managers.add(self.user)
        self.manage = reverse('diploma-manage', args=[self.award.pk])
        self.url = reverse('diploma-public', args=['eg40rkv'])
        self.category = Diploma.objects.create(award=self.award, name='Oro', minimum=2,
                                                bands=2, modes=2, enabled=True)
        self.data = dict(call='ea1abc/p', day='2026-12-01')
        self.add(self.user, '20m', 'SSB', 1)
        self.add(self.other, '40m', 'CW', 2)

    def add(self, user, band, mode, day, call='EA1ABC/P'):
        QSO.objects.create(operator=user, award=self.award, call=call, batch_id=uuid4(),
                           qso_date=date(2026, 12, day), time_on=time(12), band=band, mode=mode)

    def test_manager_preview_and_publication(self):
        data = dict(name='Plata', minimum=3, bands=1, modes=1, enabled='on', action='save')
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(self.manage, data).status_code, 403)
        self.client.force_login(self.user)
        self.assertContains(self.client.get(self.manage), '/diplomas/EG40RKV/')
        preview = self.client.post(self.manage, dict(data, action='preview'))
        self.assertTrue(preview.content.startswith(b'%PDF'))
        self.assertEqual(Diploma.objects.count(), 1)
        self.assertFalse(DiplomaIssue.objects.exists())
        self.assertEqual(self.client.post(self.manage, data).status_code, 302)
        self.assertEqual(self.client.post(self.manage, dict(data, name='Otra', modes=0)).status_code, 200)
        self.assertEqual(Diploma.objects.count(), 2)
        self.assertNotContains(self.client.get(self.url), self.user.username)

    def test_issue_repeat_and_verification(self):
        result = self.client.post(self.url, self.data)
        self.assertEqual(result.context['totals'], dict(minimum=2, bands=2, modes=2))
        for _ in range(2):
            pdf = self.client.post(self.url, dict(self.data, download=self.category.pk))
            self.assertTrue(pdf.content.startswith(b'%PDF'))
        issue = DiplomaIssue.objects.get()
        self.assertEqual((issue.serial, issue.downloads, issue.call), (1, 2, 'EA1ABC/P'))
        verify = reverse('diploma-verify', args=[issue.token])
        self.assertTrue(self.client.get(verify).context['valid'])
        self.award.duplicate_rule = 'once'
        self.award.save()
        self.assertFalse(self.client.get(verify).context['valid'])
        self.assertEqual(self.client.post(self.url, dict(self.data, download=self.category.pk)).status_code, 403)
        self.category.enabled = False
        self.category.save()
        self.assertEqual(self.client.get(verify).status_code, 404)
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_invalid_queries_and_cross_award_download(self):
        private = Diploma.objects.create(award=self.award, name='Hidden')
        foreign = Diploma.objects.create(award=Award.objects.create(name='EG1X'), name='Other', enabled=True)
        self.assertNotContains(self.client.get(self.url), 'Hidden')
        for category in (private, foreign):
            self.assertEqual(self.client.post(self.url, dict(self.data, download=category.pk)).status_code, 404)
        for change in (dict(call='EA1ABC'), dict(day='2026-12-03')):
            result = self.client.post(self.url, dict(self.data, download=self.category.pk, **change))
            self.assertIsNone(result.context['totals'])
        self.assertFalse(DiplomaIssue.objects.exists())

    def test_dedup_and_sequence(self):
        self.award.duplicate_rule = 'band_mode'
        self.award.save()
        self.add(self.other, '20m', 'SSB', 3)
        self.assertEqual(self.client.post(self.url, self.data).context['totals']['minimum'], 2)
        for call in ('EA1ABC/P', 'DL1ABC'):
            if call == 'DL1ABC':
                self.add(self.user, '20m', 'SSB', 1, call)
                self.add(self.other, '40m', 'CW', 2, call)
            self.client.post(self.url, dict(self.data, call=call, download=self.category.pk))
        self.assertEqual(DiplomaIssue.objects.get(call='DL1ABC').serial, 2)
        self.client.force_login(self.user)
        row = self.client.get(self.manage).context['categories'][0]
        self.assertEqual((row.issued, row.downloads), (2, 2))

    def test_link_from_qsl(self):
        card = QSLCard.objects.create(award=self.award, enabled=True)
        url = reverse('qsl-public', args=[card.token])
        self.assertContains(self.client.get(url), '/diplomas/EG40RKV/')
        self.category.enabled = False
        self.category.save()
        self.assertNotContains(self.client.get(url), '/diplomas/')

    def test_edit_preserves_issued_name_and_rejects_impossible_rule(self):
        self.client.post(self.url, dict(self.data, download=self.category.pk))
        self.client.force_login(self.user)
        url = reverse('diploma-edit', args=[self.award.pk, self.category.pk])
        data = dict(action='save', name='Plata', minimum=2, bands=1, modes=1)
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.category.refresh_from_db()
        self.assertEqual(self.category.name, 'Oro')
        self.assertFalse(self.category.enabled)
        self.award.duplicate_rule = 'once'
        self.award.save()
        self.assertTrue(self.client.post(self.manage, data).context['form'].non_field_errors())
