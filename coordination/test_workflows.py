"""Cross-feature workflows using separate operator and public sessions."""

from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .management.commands.qso_worker import next_job
from .models import Award, Diploma, Operator, QSLCard, Reservation
from .qso_import import ASYNC_THRESHOLD, process_job


class ActivationWorkflow(TestCase):
    def setUp(self):
        self.award = Award.objects.create(
            name='EG1FLOW',
            is_restricted=True,
            duplicate_rule='daily_band_mode',
            diploma_rates={'SSB': 5, 'CW': 10},
        )
        self.operator = Operator.objects.create_user(username='EA1A')
        self.manager = Operator.objects.create_user(username='EA1B')
        self.award.members.add(self.operator)
        self.award.managers.add(self.manager)
        self.client.force_login(self.operator)
        self.staff = Client()
        self.staff.force_login(self.manager)
        self.log = reverse('qso-log', args=[self.award.pk])

    def test_confirm_switch_and_release_across_sessions(self):
        reserve = reverse('reserve', args=[self.award.pk])
        state = reverse('activity-state', args=[self.award.pk])
        revision = self.staff.get(state).json()['revision']
        slot = {'band': '20m', 'mode': 'SSB'}
        self.assertEqual(self.client.post(reserve, slot).status_code, 200)
        self.assertFalse(Reservation.objects.exists())
        self.assertEqual(self.client.post(reserve, dict(slot, confirmed='1')).status_code, 302)
        change = self.staff.get(state, {'revision': revision}).json()
        self.assertNotEqual(change['revision'], revision)
        self.assertIn(self.operator.username, change['html'])
        self.client.post(reserve, dict(band='40m', mode='CW', confirmed='1'))
        active = Reservation.objects.get(ended_at=None)
        self.assertEqual((active.band, active.mode), ('40m', 'CW'))
        release = reverse('release', args=[active.pk])
        self.assertEqual(self.staff.post(release, {'confirmed': '1'}).status_code, 403)
        self.assertEqual(self.client.post(release).status_code, 200)
        self.assertTrue(Reservation.objects.filter(ended_at=None).exists())
        self.assertEqual(self.client.post(release, {'confirmed': '1'}).status_code, 302)
        self.assertFalse(Reservation.objects.filter(ended_at=None).exists())

    def queue_log(self):
        # Pad only the header to exercise the real background queue threshold.
        raw = b' ' * ASYNC_THRESHOLD + b'<eoh>'
        for mode, hour in [('SSB', '11'), ('SSB', '12'), ('CW', '13')]:
            raw += f'<call:6>EA1XYZ<freq:6>14.250<mode:{len(mode)}>{mode}<qso_date:8>20260101<time_on:6>{hour}0000<eor>'.encode()
        response = self.staff.post(
            self.log,
            {'upload_for': self.operator.pk, 'file': SimpleUploadedFile('activity.adi', raw)},
        )
        self.assertRedirects(response, self.log)
        return next_job()['pk']

    def test_import_to_public_documents_and_revalidation(self):
        card = QSLCard.objects.create(award=self.award, enabled=True, include_duplicates=False)
        category = Diploma.objects.create(
            award=self.award, name='Oro', enabled=True, points=15, rules={'system': 'shared'}
        )
        job = self.queue_log()
        batch = self.award.qso_batches.get()
        status = reverse('qso-progress', args=[self.award.pk, batch.token])
        self.assertFalse(self.client.get(status).json()['done'])
        process_job(job)
        self.assertEqual(self.client.get(status).json()['inserted'], 3)
        page = self.client.get(self.log, {'qso_status': 'valid'})
        self.assertEqual(page.context['qso_count'], 2)
        self.assertEqual(page.context['summary']['main_band'], '20m')
        public = Client()
        query = dict(call='ea1xyz', day='2026-01-01')
        qsl = reverse('qsl-callsign', args=[self.award.name])
        diploma = reverse('diploma-public', args=[self.award.name])
        self.assertTrue(public.post(qsl, dict(query, format='PDF')).content.startswith(b'%PDF'))
        self.assertEqual(public.post(diploma, query).context['total_points'], 15)
        request = dict(query, download=category.pk)
        self.assertTrue(public.post(diploma, request).content.startswith(b'%PDF'))
        verify = reverse('diploma-verify', args=[category.issues.get().token])
        self.assertTrue(public.get(verify).context['valid'])
        undo = reverse('qso-batch-delete', args=[self.award.pk, batch.token])
        self.assertEqual(self.staff.post(undo).status_code, 302)
        self.assertFalse(public.get(verify).context['valid'])
        self.assertNotIn('Content-Disposition', public.post(diploma, request))
        self.assertNotIn('Content-Disposition', public.post(qsl, dict(query, format='PDF')))
        card.refresh_from_db()
        self.assertEqual(card.downloads, 1)

    def test_closed_activity_pauses_queue_until_admin_review(self):
        job = self.queue_log()
        self.award.end_date = timezone.now().date() - timedelta(days=1)
        self.award.save()
        self.assertIsNone(next_job())
        process_job(job)
        self.assertFalse(self.award.qsos.exists())
        url = reverse('award-review', args=[self.award.pk])
        self.assertEqual(self.staff.post(url, {'review': 'open'}).status_code, 403)
        admin = Operator.objects.create_user(username='EA1ADMIN', is_coordinator=True)
        self.staff.force_login(admin)
        self.assertEqual(self.staff.post(url, {'review': 'open'}).status_code, 302)
        self.assertEqual(next_job()['pk'], job)
        process_job(job)
        self.assertEqual(self.award.qsos.count(), 3)
        self.staff.post(url, {'review': 'close'})
        self.award.refresh_from_db()
        self.assertTrue(self.award.frozen)
