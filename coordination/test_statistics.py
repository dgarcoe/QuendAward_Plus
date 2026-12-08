from datetime import datetime, timedelta, timezone
from django.test import TestCase
from django.urls import reverse
from .models import Operator, Award, Reservation


class ExpandedStatisticsTests(TestCase):
    def test_utc_groups_duration_scope_and_all_tabs(self):
        user = Operator.objects.create_user(username='EA1STATS')
        award = Award.objects.create(name='EG1STATS')
        other = Award.objects.create(name='EG1OTHERSTATS')
        # 00:30 +02:00 belongs to the preceding date at 22:30 UTC.
        start = datetime(2026, 12, 8, 0, 30, tzinfo=timezone(timedelta(hours=2)))
        Reservation.objects.create(operator=user, award=award, band='20m',mode='SSB',started_at=start,ended_at=start+timedelta(minutes=90))
        Reservation.objects.create(operator=user, award=award, band='40m',mode='CW',started_at=start+timedelta(days=1))
        Reservation.objects.create(operator=user, award=other, band='20m',mode='SSB',started_at=start,ended_at=start+timedelta(minutes=20))
        self.client.force_login(user)
        url=reverse('statistics', args=[award.pk])
        response=self.client.get(url)
        self.assertEqual(response.context['count'],1)
        self.assertEqual(response.context['total_minutes'],90)
        self.assertEqual(str(response.context['dates'][0]['name']),'2026-12-07')
        self.assertEqual(response.context['hours'][22]['count'],1)
        self.assertEqual(sum(p['count'] for p in response.context['hours']),1)
        pair=next(r for r in response.context['band_modes'] if r['band']=='20m')['cells'][0]
        self.assertEqual((pair['count'],pair['minutes']),(1,90))
        for section in ['timeline','operators','bands','hours','recent']:
            self.assertEqual(self.client.get(url,{'section':section}).status_code,200)
        self.assertEqual(self.client.get(url,{'section':'bogus'}).context['section'],'timeline')
        award.is_restricted=True
        award.save()
        self.assertEqual(self.client.get(url).status_code,403)

    def test_chart_durations_and_mode_totals(self):
        from types import SimpleNamespace
        from .statistics import summarize, duration
        self.assertEqual(duration(59 * 3600 + 2 * 60), '59h 2m')
        self.assertEqual(duration(28 * 60 + 59), '28m')
        self.assertEqual(duration(0), '0m')
        start = datetime(2026, 12, 8, tzinfo=timezone.utc)
        rows = [SimpleNamespace(started_at=start, ended_at=start+timedelta(seconds=seconds),
            operator=SimpleNamespace(username='EA1TEST'), band=band, mode=mode)
            for seconds,band,mode in [(3600,'20m','SSB'),(1800,'40m','CW'),(30,'20m','SSB')]]
        result=summarize(rows)
        self.assertEqual(result['total_duration'], '1h 30m')
        self.assertEqual(result['average_duration'], '30m')
        self.assertAlmostEqual(sum(p['hours'] for p in result['mode_times']), 1.5+30/3600)
        self.assertEqual(result['bands'][0]['name'], '40m')
        self.assertEqual(result['mode_times'][0]['count'],2)
        empty=summarize([])
        self.assertEqual(empty['total_duration'],'0m')
        self.assertEqual(empty['mode_times'],[])
