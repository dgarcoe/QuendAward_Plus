from datetime import date, time
from uuid import uuid4

from django.test import TestCase
from django.urls import reverse

from .models import Award, Diploma, Operator, QSO
from .diploma_rules import system_for


class DiplomaSystemTests(TestCase):
    def setUp(self):
        self.a = Award.objects.create(name='EG40RKV', duplicate_rule='daily_band_mode')
        user = Operator.objects.create_user(username='EA1MAN')
        self.a.managers.add(user)
        self.client.force_login(user)
        self.url = reverse('diploma-manage', args=[self.a.pk])
        self.public = reverse('diploma-public', args=[self.a.name])
        self.lookup = dict(call='EA1ABC', day='2026-06-01')
        for i, (day, mode) in enumerate([(1, 'CW'), (1, 'CW'), (1, 'SSB'), (2, 'CW')]):
            QSO.objects.create(operator=user, award=self.a, call='EA1ABC', band='20m', mode=mode,
                               batch_id=uuid4(), qso_date=date(2026, 6, day), time_on=time(10, i))

    def test_qso_only(self):
        response = self.client.post(self.url, dict(system='qso', name='Bronze', minimum=3,
                                    points=90, bands=8, need_FM='on', ranking='on', enabled='on', action='save'))
        self.assertEqual(response.status_code, 302)
        c = Diploma.objects.get()
        self.assertEqual((c.rules, c.bands, c.points, c.ranking), ({}, 1, 0, False))
        result = self.client.post(self.public, self.lookup).context['categories'][0]
        self.assertEqual(result.result['minimum'], 3)
        self.assertTrue(result.earned)
        self.assertEqual(self.client.post(self.public, dict(self.lookup, download=c.pk)).status_code, 200)

    def test_points_distinct_and_bonus(self):
        data = dict(system='points', name='Silver', minimum=90, per_qso=1, per_band=2,
                    per_mode=3, plus_CW=4, ranking='on', enabled='on', action='save')
        self.assertEqual(self.client.post(self.url, dict(data, points=0)).status_code, 200)
        self.assertEqual(self.client.post(self.url, dict(data, points=19)).status_code, 302)
        result = self.client.post(self.public, self.lookup).context['categories'][0]
        self.assertTrue(result.earned)
        self.assertEqual(result.score, 3 + 2 + 6 + 8)
        page = self.client.get(reverse('diploma-ranking', args=[result.pk])).context['page']
        self.assertEqual(page[0]['points'], result.score)

    def test_legacy_modes(self):
        self.assertEqual(system_for(Diploma(minimum=7)), 'qso')
        self.assertEqual(system_for(Diploma(points=4)), 'points')
        for changes in (dict(days=3), dict(points=3, minimum=2), dict(rules={'need_CW': True}),
                        dict(rules={'area': 'es'}), dict(ranking=True)):
            self.assertEqual(system_for(Diploma(**changes)), 'custom')
