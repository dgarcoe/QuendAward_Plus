from datetime import date, time
from uuid import uuid4

from django.test import TestCase
from django.urls import reverse

from .contact_map import ContactMap, maidenhead
from .models import Award, Operator, QSO


class ContactMapTests(TestCase):
    def test_grid_centres(self):
        self.assertEqual(maidenhead('AA00'), (-89.5, -179.0))
        self.assertEqual(maidenhead('IN52'), (42.5, -9.0))
        self.assertEqual(maidenhead('IN52MA'), (42.020833, -8.958333))
        self.assertEqual(maidenhead('IN52MA00'), (42.002083, -8.995833))
        for bad in ['IN', 'XX00', 'IN52ZZ', 'IN52M', 'IN52MA0A', '<svg>']:
            self.assertIsNone(maidenhead(bad))

    def test_approximation_and_unknown(self):
        m = ContactMap()
        m.add('invalid', 'Spain', 3)
        m.add('', 'Spain', 1)
        m.add('', 'Other / unknown', 2)
        m.add(' in52 ', 'Spain', 4)
        result = m.data()
        self.assertEqual([result[k] for k in ('grid', 'dxcc', 'missing')], [4, 4, 2])
        self.assertEqual(len(result['points']), 2)
        self.assertIn([-3.43, 40.32, 4, 'dxcc', 'Spain'], result['points'])

    def test_map_respects_log_scope(self):
        a = Award.objects.create(name='EG40RKV')
        manager = Operator.objects.create_user(username='EA1MAN')
        user = Operator.objects.create_user(username='EA1OP')
        a.managers.add(manager)
        for operator, band, grid in [(user, '20m', 'IN52'), (manager, '40m', 'JN00')]:
            QSO.objects.create(operator=operator, award=a, call='EA1ABC', band=band, mode='SSB',
                               qso_date=date(2026, 6, 1), time_on=time(12), gridsquare=grid, batch_id=uuid4())
        url = reverse('qso-log', args=[a.pk])
        self.client.force_login(user)
        response = self.client.get(url, {'section': 'map'})
        self.assertContains(response, 'data-initial="map"')
        self.assertContains(response, 'data-save="all"')
        self.assertEqual(response.context['qso_chart_data']['map']['grid'], 1)
        self.assertNotContains(response, 'JN00')
        self.client.force_login(manager)
        self.assertEqual(self.client.get(url).context['qso_chart_data']['map']['grid'], 2)
        result = self.client.get(url, {'band': '40m'}).context['qso_chart_data']['map']
        self.assertEqual(result['points'][0][-1], 'JN00')
        self.assertEqual(result['grid'], 1)
