from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from .forms import AwardForm
from .management.commands.qso_worker import next_job
from .models import Award, Diploma, Operator, QSOImportJob, QSOUploadBatch, QSLCard
from .qso_import import process_job
from .services import close_expired, reserve
from .award_access import visible_awards


class ActivityTimeTests(TestCase):
    def setUp(self):
        self.user = Operator.objects.create_user(username='EA1TIME')
        self.award = Award.objects.create(name='EG1TIME', start_date=date(2026, 3, 29),
                                          end_date=date(2026, 3, 29), time_zone='Europe/Madrid')
        self.award.managers.add(self.user)

    def test_calendar_boundaries(self):
        for zone, day, offset, hours in [
            ('Europe/Madrid', date(2026, 3, 29), 1, 23),
            ('Europe/Madrid', date(2026, 10, 25), 2, 25),
            ('Atlantic/Canary', date(2026, 7, 1), 1, 24),
            ('UTC', date(2026, 7, 1), 0, 24),
            ('America/New_York', date(2026, 7, 1), -4, 24),
        ]:
            with self.subTest(zone=zone, day=day), patch('django.utils.timezone.now') as clock:
                a = Award(start_date=day, end_date=day, time_zone=zone)
                start = datetime.combine(day, datetime.min.time(), timezone.utc) - timedelta(hours=offset)
                clock.return_value = start - timedelta(seconds=1)
                self.assertTrue(a.scheduled)
                clock.return_value = start
                self.assertTrue(a.operating)
                self.assertEqual(a.closing_time, start + timedelta(hours=hours))
                clock.return_value = a.closing_time - timedelta(seconds=1)
                self.assertTrue(a.operating)
                clock.return_value = a.closing_time
                self.assertTrue(a.finished)
                self.assertFalse(a.operating)

    @patch('django.utils.timezone.now')
    def test_opening_and_closing(self, clock):
        clock.return_value = datetime(2026, 3, 28, 22, 59, tzinfo=timezone.utc)
        self.client.force_login(self.user)
        a = self.award
        QSLCard.objects.create(award=a, enabled=True)
        d = Diploma.objects.create(award=a, enabled=True, ranking=True, name='Oro')
        urls = [reverse('qsl-callsign', args=[a.name]), reverse('diploma-public', args=[a.name]),
                reverse('diploma-ranking', args=[d.pk])]
        state = reverse('activity-state', args=[a.pk])
        before = self.client.get(state).json()
        self.assertIn('Europe/Madrid', before['html'])
        self.assertFalse(visible_awards(self.user).exists())
        with self.assertRaises(ValidationError):
            reserve(self.user, a.pk, '20m', 'CW')
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 404)
        data = b'<call:6>EA1ABC<band:3>20m<mode:2>CW<qso_date:8>20260329<time_on:6>120000<eor>'
        response = self.client.post(reverse('qso-log', args=[a.pk]), {'file': SimpleUploadedFile('test.adi', data)})
        self.assertEqual(response.status_code, 403)
        batch = QSOUploadBatch.objects.create(token=uuid4(), award=a, operator=self.user, filename='test.adi')
        job = QSOImportJob.objects.create(batch=batch, payload=data, size=len(data))
        self.assertIsNone(next_job())
        process_job(job.pk)
        self.assertFalse(a.qsos.exists())
        clock.return_value += timedelta(minutes=1)
        self.assertTrue(visible_awards(self.user).exists())
        self.assertNotEqual(before['revision'], self.client.get(state).json()['revision'])
        process_job(next_job()['pk'])
        self.assertEqual(a.qsos.count(), 1)
        row = reserve(self.user, a.pk, '20m', 'CW')
        clock.return_value = a.closing_time + timedelta(minutes=5)
        close_expired(a)
        row.refresh_from_db()
        self.assertEqual(row.ended_at, a.closing_time)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 200)

    def test_default_and_validation(self):
        self.assertEqual(Award().time_zone, 'UTC')
        self.assertFalse(Award(is_active=False).operating)
        self.assertTrue(Award().operating)
        form = AwardForm({'name': 'EG1NEW', 'time_zone': 'Mars/Olympus'})
        self.assertIn('time_zone', form.errors)
