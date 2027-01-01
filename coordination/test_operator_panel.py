from datetime import timedelta
from uuid import uuid4

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Award, Operator, QSO, Reservation
from .web.panel import operator_metrics


class OperatorPanelTests(TestCase):
    def setUp(self):
        self.user = Operator.objects.create(username='EA1ABC')
        self.client.force_login(self.user)
        self.award = Award.objects.create(name='EG1TEST')
        self.now = timezone.now()
        self.slot = Reservation.objects.create(
            award=self.award, operator=self.user, started_at=self.now-timedelta(minutes=30),
            band='20m', mode='SSB', sync_hz=14250000, sync_seen_at=self.now,
        )

    def contact(self, call, live):
        return QSO.objects.create(
            award=self.award, operator=self.user, call=call, batch_id=uuid4(),
            live_id=uuid4() if live else None, origin='Manual' if live else 'ADIF',
            band='20m', mode='SSB', qso_date=self.now.date(), time_on=self.now.time(),
        )

    def test_metrics_and_poll(self):
        self.contact('EA1OLD', False)
        panel = self.client.get(reverse('award', args=[self.award.pk]))
        self.assertContains(panel, '14250.00 kHz')
        self.contact('EA1NEW', True)
        url = reverse('activity-state', args=[self.award.pk])
        params = {'revision': panel.context['matrix_revision']}
        self.assertNotIn('metrics', self.client.get(url, params).json())
        result = self.client.get(url, dict(params, metrics='1')).json()
        self.assertIn('EA1NEW', result['metrics'])
        self.assertNotIn('EA1OLD', result['metrics'])
        self.assertEqual(operator_metrics(self.award, self.slot)['rate'], 2)
        self.assertEqual(operator_metrics(self.award, None)['total'], 2)

    def test_log(self):
        self.contact('EA1ABC', False)
        self.contact('EA2ABC', True)
        url = reverse('qso-log', args=[self.award.pk])
        self.assertEqual(self.client.get(url, {'log_revision':'1'}).json()['count'], 2)
        for key, first in [('call','EA1ABC'),('-call','EA2ABC')]:
            page = self.client.get(url, {'sort':key})
            self.assertContains(page, 'id="contact-table"')
            self.assertEqual(page.context['qsos'][0].call, first)

    def test_duplicates_keep_their_flags_after_sorting(self):
        self.award.duplicate_rule = 'once'
        self.award.save()
        row = self.contact('EA1XYZ', True)
        row.pk = None
        row.live_id = uuid4()
        row.band = '10m'
        row.save()
        response = self.client.get(reverse('qso-log', args=[self.award.pk]), {'sort':'band'})
        self.assertContains(response, 'class="duplicate-row"', count=1)
        self.assertContains(response, 'class="secondary row-detail"', count=2)
        self.assertTrue(response.context['qsos'][0].is_duplicate)
