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
        self.assertEqual(result.context['totals'], dict(minimum=2, bands=2, modes=2, days=2, pairs=2))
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

    def test_scoring_and_public_ranking(self):
        category = self.category
        category.per_qso, category.per_day, category.per_pair = 2, 3, 5
        category.days, category.pairs, category.points = 2, 2, 21
        category.save()
        url = reverse('diploma-ranking', args=[category.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        category.ranking = True
        category.save()
        self.award.duplicate_rule = 'band_mode'
        self.award.save()
        self.add(self.other, '20m', 'SSB', 3)
        self.add(self.other, '40m', 'CW', 1, 'EA3XYZ')
        self.add(self.other, '40m', 'CW', 2, 'EA4XYZ')
        result = self.client.post(self.url, self.data)
        self.assertEqual(result.context['categories'][0].score, 20)
        self.assertFalse(result.context['categories'][0].earned)
        self.assertEqual(self.client.post(self.url, dict(self.data, download=category.pk)).status_code, 403)
        board = self.client.get(url)
        self.assertEqual([(r['position'], r['points']) for r in board.context['page']], [(1, 20), (2, 10), (2, 10)])
        self.assertNotContains(board, self.other.username)
        self.add(self.user, '15m', 'CW', 4)
        self.assertTrue(self.client.post(self.url, self.data).context['categories'][0].earned)
        category.enabled = False
        category.save()
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_optional_name_is_not_saved(self):
        from unittest.mock import patch
        from .diplomas import certificate
        with patch('coordination.diplomas.certificate', wraps=certificate) as render_pdf:
            response = self.client.post(self.url, dict(self.data, download=self.category.pk, person=' Ana   López '))
            self.assertEqual(render_pdf.call_args.args[-1], 'Ana López')
        self.assertTrue(response.content.startswith(b'%PDF'))
        issue = DiplomaIssue.objects.get()
        self.assertNotIn('Ana López', str(issue.__dict__))
        self.assertNotContains(self.client.get(reverse('diploma-verify', args=[issue.token])), 'Ana López')

    def test_layout_preview_validation_and_copy(self):
        from .diploma_layout import defaults
        self.client.force_login(self.user)
        url = reverse('diploma-edit', args=[self.award.pk, self.category.pk])
        payload = dict(defaults(self.category), editor=1, name='Oro', minimum=2, bands=2, modes=2,
                       days=1, pairs=1, points=0, per_qso=1, per_day=0, per_pair=0, enabled='on')
        payload['recipient_x'] = 42
        layers = self.client.post(url, dict(payload, action='layers'))
        self.assertIn('person', layers.json())
        self.assertEqual(self.client.post(url, dict(payload, action='layers', qr_x=2200)).status_code, 400)
        self.assertEqual(self.client.post(url, dict(payload, action='save')).status_code, 302)
        source = self.category
        source.refresh_from_db()
        self.assertEqual(source.layout['recipient_x'], 42)
        target = Diploma.objects.create(award=self.award, name='Plata', minimum=7)
        target_url = reverse('diploma-edit', args=[self.award.pk, target.pk])
        copy = self.client.post(target_url, dict(action='copy', source=source.pk))
        self.assertEqual(copy.context['layout']['recipient_x'].value(), 42)
        self.assertFalse(copy.context['form'].is_bound)
        self.assertEqual(copy.context['form']['name'].value(), 'Plata')
        target.refresh_from_db()
        self.assertFalse(target.layout)
        self.client.post(target_url, dict(action='save', source=source.pk, name='Plata', minimum=7, bands=1, modes=1))
        target.refresh_from_db()
        self.assertEqual(target.layout, source.layout)
        self.assertFalse(target.enabled)
        self.assertEqual(target.minimum, 7)
        foreign = Diploma.objects.create(award=Award.objects.create(name='EG8TEST'), name='Extra')
        for action in ('copy', 'save'):
            self.assertEqual(self.client.post(target_url, dict(payload, action=action, source=foreign.pk)).status_code, 404)

    def test_category_list_and_duplicate_draft(self):
        from unittest.mock import patch

        self.client.force_login(self.user)
        original = Diploma.objects.create(
            award=self.award, name='Bronce', minimum=3, enabled=True,
            layout={'recipient_x': 42}, artwork=b'original',
        )
        issue = DiplomaIssue.objects.create(diploma=original, call='EA1ABC', serial=1, downloads=4)
        url = f'{self.manage}?duplicate={original.pk}'
        with patch('coordination.diplomas.layers') as layers:
            listing = self.client.get(self.manage)
            layers.assert_not_called()
        self.assertNotContains(listing, 'id="designer"')
        self.assertContains(listing, url)
        self.assertContains(listing, self.manage + '?new=1')
        self.assertContains(self.client.get(self.manage + '?new=1'), 'id="designer"')
        draft = self.client.get(url)
        self.assertEqual(draft.context['target'], 3)
        self.assertEqual(draft.context['layout']['recipient_x'].value(), 42)
        self.assertFalse(draft.context['form']['name'].value())
        self.assertFalse(draft.context['form']['enabled'].value())
        self.assertEqual(self.award.diplomas.count(), 2)
        saved = self.client.post(url, dict(action='save', name='Plata', shared_method='qso', target=5))
        self.assertRedirects(saved, self.manage)
        copy = self.award.diplomas.get(name='Plata')
        self.assertEqual(copy.minimum, 5)
        self.assertFalse(copy.enabled)
        self.assertFalse(copy.issues.exists())
        self.assertEqual(copy.layout, original.layout)
        self.assertEqual(copy.artwork, original.artwork)
        original.refresh_from_db()
        self.assertTrue(original.enabled)
        self.assertEqual(original.minimum, 3)
        self.assertEqual(original.issues.get().downloads, issue.downloads)

    def test_duplicate_is_scoped_to_current_award(self):
        foreign = Diploma.objects.create(award=Award.objects.create(name='EG8TEST'), name='Extra')
        url = f'{self.manage}?duplicate={foreign.pk}'
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {'action': 'save'}).status_code, 404)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.manage + '?new=1').status_code, 403)
        self.assertEqual(self.client.get(self.manage + '?duplicate=1').status_code, 403)
