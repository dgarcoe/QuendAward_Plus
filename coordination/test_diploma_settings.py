from datetime import date, time, timedelta
from uuid import uuid4

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .diploma_settings import DEFAULT_RATES, rate
from .models import Award, Operator, QSO


class SharedScoringTests(TestCase):
    def setUp(self):
        self.award = Award.objects.create(name='EG40RKV')
        self.user = Operator.objects.create_user(username='EA1MAN')
        self.award.managers.add(self.user)
        self.client.force_login(self.user)
        self.url = reverse('diploma-manage', args=[self.award.pk])
        self.public = reverse('diploma-public', args=[self.award.name])
        self.rules = dict(action='settings', method='points', duplicate_rule='daily_band_mode',
                          **{'rate_'+k: v for k, v in DEFAULT_RATES.items()})
        self.query = dict(call='EA1ABC', day='2026-06-01')
        for i, (band, mode) in enumerate([('40m', 'SSB'), ('20m', 'CW'), ('15m', 'FT8'),
                                          ('10m', 'SSB'), ('10m', 'SSB')]):
            QSO.objects.create(operator=self.user, award=self.award, call='EA1ABC', band=band, mode=mode,
                               batch_id=uuid4(), qso_date=date(2026, 6, 1), time_on=time(10, i))

    def test_scoring_and_verification(self):
        self.assertEqual(self.client.post(self.url, self.rules).status_code, 302)
        for name, target in [('Bronze', 20), ('Silver', 40)]:
            response = self.client.post(self.url, dict(action='save', shared_method='points', name=name,
                                        target=target, enabled='on', per_qso=100, plus_CW=90))
            self.assertEqual(response.status_code, 302)
        result = self.client.post(self.public, self.query).context
        self.assertEqual(result['total_points'], 22)
        self.assertEqual(result['totals']['minimum'], 4)
        self.assertEqual(sum(pts for _, cells in result['grid'] for _, pts in cells), 22)
        bronze, silver = result['categories']
        self.assertTrue(bronze.earned)
        self.assertEqual(silver.result['missing'][0][1], 18)
        self.assertEqual(self.client.post(self.public, dict(self.query, download=silver.pk)).status_code, 403)
        response = self.client.post(self.public, dict(self.query, download=bronze.pk))
        self.assertTrue(response.content.startswith(b'%PDF'))
        verify = reverse('diploma-verify', args=[bronze.issues.get().token])
        self.assertTrue(self.client.get(verify).context['valid'])
        self.client.post(self.url, dict(self.rules, rate_CW=0))
        self.assertFalse(self.client.get(verify).context['valid'])
        self.assertEqual(self.client.post(self.public, self.query).context['total_points'], 12)

    def test_conversion_requires_targets_and_preserves_legacy(self):
        c = self.award.diplomas.create(name='Bronze', minimum=3)
        old = self.award.diplomas.create(name='CW', minimum=2, rules={'need_CW': True})
        key = f'target_{c.pk}'
        self.assertEqual(self.client.post(self.url, self.rules).status_code, 200)
        self.award.refresh_from_db()
        self.assertFalse(self.award.diploma_rates)
        self.assertEqual(self.award.duplicate_rule, 'none')
        self.assertEqual(self.client.post(self.url, {**self.rules, key: 20}).status_code, 302)
        c.refresh_from_db()
        self.assertEqual((c.minimum, c.points), (1, 20))
        self.assertEqual(self.client.post(self.url, dict(action='save', shared_method='qso', target=5)).status_code, 409)
        self.assertEqual(self.client.post(self.url, {**self.rules, 'method': 'qso', key: 3}).status_code, 302)
        c.refresh_from_db()
        self.assertEqual((c.minimum, c.points, c.rules), (3, 0, {}))
        old.refresh_from_db()
        self.assertEqual((old.minimum, old.rules), (2, {'need_CW': True}))

    def test_access_and_freeze(self):
        self.client.force_login(Operator.objects.create_user(username='EA1USER'))
        self.assertEqual(self.client.post(self.url, self.rules).status_code, 403)
        self.client.force_login(self.user)
        self.award.end_date = timezone.now().date() - timedelta(days=1)
        self.award.save()
        self.assertEqual(self.client.post(self.url, self.rules).status_code, 403)

    def test_aliases_and_invalid_rates(self):
        self.assertEqual([rate(DEFAULT_RATES, mode) for mode in ('USB', 'LSB', 'PSK31', 'CWR', 'OTHER')],
                         [5, 5, 5, 10, 0])
        self.assertEqual(self.client.post(self.url, dict(self.rules, rate_SSB=-1)).status_code, 200)
        self.assertEqual(self.client.post(self.url, dict(self.rules, **{'rate_'+k:0 for k in DEFAULT_RATES})).status_code, 200)

    def test_public_standings_opt_in_and_levels(self):
        board = reverse('award-standings', args=[self.award.name])
        self.assertEqual(self.client.get(board).status_code, 404)
        self.award.diplomas.create(name='Bronze', minimum=2, enabled=True)
        self.award.diplomas.create(name='Silver', minimum=4, enabled=True)
        self.award.diplomas.create(name='Hidden', minimum=5)
        self.award.duplicate_rule = 'daily_band_mode'
        self.award.save()
        self.assertNotContains(self.client.get(self.public), board)
        self.assertEqual(self.client.get(board).status_code, 404)
        enable = dict(action='standings', public_standings='on')
        self.assertRedirects(self.client.post(self.url, enable), self.url)
        self.assertContains(self.client.get(self.url), board)
        self.client.logout()
        self.assertContains(self.client.get(self.public), board)
        page = self.client.get(board)
        self.assertEqual(page['Content-Language'], 'en')
        self.assertNotContains(page, self.user.username)
        self.assertNotContains(page, 'Hidden')
        row = page.context['page'][0]
        self.assertEqual((row['minimum'], row['earned']), (4, ['Silver']))
        self.client.force_login(Operator.objects.create_user(username='EA1OTHER'))
        self.assertEqual(self.client.post(self.url, dict(action='standings')).status_code, 403)
        self.client.force_login(self.user)
        self.client.post(self.url, dict(action='standings'))
        self.assertEqual(self.client.get(board).status_code, 404)

    def test_point_standings_ties_and_publication(self):
        self.client.post(self.url, self.rules)
        self.client.post(self.url, dict(action='standings', public_standings='on'))
        board = reverse('award-standings', args=['eg40rkv'])
        self.assertEqual(self.client.get(board).status_code, 404)
        self.client.post(self.url, dict(action='save', shared_method='points', name='Gold',
                                       target=22, enabled='on'))
        for call, mode in [('EA2XYZ', 'CW'), ('EA3XYZ', 'CWR'), ('EA4XYZ', 'USB')]:
            QSO.objects.create(operator=self.user, award=self.award, call=call, band='20m',
                               mode=mode, batch_id=uuid4(), qso_date=date(2026, 6, 1), time_on=time(12))
        page = self.client.get(board).context['page']
        self.assertEqual([(r['position'], r['points']) for r in page], [(1, 22), (2, 10), (2, 10), (4, 5)])
        self.assertEqual(page[0]['earned'], ['Gold'])
        self.assertEqual(page[1]['earned'], [])
        self.award.refresh_from_db()
        self.award.start_date = timezone.now().date() + timedelta(days=2)
        self.award.save()
        self.assertEqual(self.client.get(board).status_code, 404)
