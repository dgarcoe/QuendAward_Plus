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
