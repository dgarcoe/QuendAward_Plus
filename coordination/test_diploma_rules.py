from datetime import timedelta, time
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .diploma_rules import Advanced, applies
from .models import Award, Diploma, Operator, QSO, Reservation
from .services import close_expired, reserve, can_change_log


class ResultsTests(TestCase):
    def setUp(self):
        self.today = timezone.now().date()
        self.a = Award.objects.create(name='EG40RKV', end_date=self.today)
        self.manager = Operator.objects.create_user(username='EA1MAN')
        self.a.managers.add(self.manager)
        self.c = Diploma.objects.create(award=self.a, name='Oro', enabled=True, ranking=True,
                                        points=10, rules={'area': 'es', 'need_CW': True, 'plus_CW': 2,
                                        'plus_20m': 3, 'special_day': str(self.today), 'extra': 4,
                                        'valid_from': str(self.today)})
        self.url = reverse('diploma-public', args=[self.a.name])
        self.data = {'call': 'EA1ABC', 'day': str(self.today)}
        for call, offset in [('EA1ABC', 0), ('EA1ABC', 1), ('DL1ABC', 0)]:
            QSO.objects.create(operator=self.manager, award=self.a, call=call, batch_id=uuid4(),
                               qso_date=self.today-timedelta(days=offset), time_on=time(12), band='20m', mode='CW')

    def test_scoring_and_dates(self):
        result = self.client.post(self.url, self.data).context
        self.assertEqual(result['grid'], [('20m', [2])])
        self.assertEqual(result['categories'][0].score, 10)
        ranking = self.client.get(reverse('diploma-ranking', args=[self.c.pk])).context['page']
        self.assertEqual([(r['call'], r['points']) for r in ranking], [('EA1ABC', 10)])
        self.assertEqual(self.client.post(self.url, dict(self.data, download=self.c.pk)).status_code, 200)
        self.c.rules['need_FM'] = True
        self.c.save()
        self.assertEqual(self.client.post(self.url, dict(self.data, download=self.c.pk)).status_code, 403)
        self.assertFalse(self.client.get(reverse('diploma-verify', args=[self.c.issues.get().token])).context['valid'])

    def test_areas_and_validation(self):
        self.assertTrue(applies('es', 'EA8ABC'))
        self.assertTrue(applies('eu', 'DL1ABC'))
        self.assertTrue(applies('dx', 'K1ABC'))
        self.assertFalse(applies('dx', 'EA1ABC/MM'))
        self.assertFalse(Advanced({'valid_to': '2026-01-01', 'valid_from': '2026-01-02'}, self.a, {}).is_valid())
        self.a.duplicate_rule = 'once'
        self.assertFalse(Advanced({'need_CW': 'on', 'need_FM': 'on'}, self.a, {}).is_valid())

    def test_freeze_and_review(self):
        self.assertFalse(self.a.finished)
        self.a.end_date = self.today-timedelta(days=1)
        self.a.save()
        row = Reservation.objects.create(award=self.a, operator=self.manager, band='20m', mode='CW',
                                         started_at=timezone.now()-timedelta(days=2))
        close_expired(self.a)
        row.refresh_from_db()
        self.assertEqual((row.ended_at.date(), row.ended_at.time()), (self.today, time()))
        self.client.force_login(self.manager)
        review = reverse('award-review', args=[self.a.pk])
        for url in ('award-review', 'qso-clear', 'diploma-manage', 'manage-award'):
            self.assertEqual(self.client.post(reverse(url, args=[self.a.pk]), {'review': 'open'}).status_code, 403)
        self.assertEqual(self.client.post(self.url, dict(self.data, download=self.c.pk)).status_code, 200)
        admin = Operator.objects.create_user(username='EA1ADMIN', is_coordinator=True)
        self.client.force_login(admin)
        self.assertContains(self.client.get(reverse('manage-award', args=[self.a.pk])), review)
        self.assertEqual(self.client.post(review, {'review': 'open'}).status_code, 302)
        self.a.refresh_from_db()
        self.assertTrue(can_change_log(self.manager, self.a))
        self.assertFalse(can_change_log(Operator.objects.create_user(username='EA1USR'), self.a))
        with self.assertRaises(ValidationError):
            reserve(self.manager, self.a.pk, '20m', 'CW')
        self.client.post(review, {'review': 'close'})
        self.a.refresh_from_db()
        self.assertTrue(self.a.frozen)
