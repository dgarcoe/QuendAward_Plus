from datetime import datetime, timezone
from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase
from django.urls import reverse

from .models import Award, Operator, QSO, QSOUploadBatch
from .services import reserve


class LiveTests(TestCase):
    def setUp(self):
        self.user = Operator.objects.create_user(username='EA1A')
        self.award = Award.objects.create(name='EG1X')
        self.slot = reserve(self.user, self.award.pk, '20m', 'SSB')
        self.client.force_login(self.user)
        self.url = reverse('live-qso', args=[self.award.pk])
        self.data = dict(
            call='ea1rfi/p',
            reservation=self.slot.pk,
            token=uuid4().hex,
            frequency='14.25',
            rst_sent='59',
            rst_rcvd='57',
        )

    def test_save_retry_and_undo(self):
        response = self.client.post(self.url, self.data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), self.client.post(self.url, self.data).json())
        qso = QSO.objects.get()
        self.assertEqual(
            (qso.operator, qso.call, qso.band, qso.mode), (self.user, 'EA1RFI/P', '20m', 'SSB')
        )
        self.assertEqual(QSOUploadBatch.objects.get().inserted, 1)
        self.assertEqual(self.client.post(self.url, dict(self.data, call='EB1X')).status_code, 409)
        self.assertEqual(
            self.client.post(
                self.url, dict(self.data, action='undo', token=response.json()['id'])
            ).status_code,
            200,
        )
        self.assertFalse(QSO.objects.exists())
        self.assertFalse(QSOUploadBatch.objects.exists())

    def test_slot_ownership_and_closure(self):
        other = Operator.objects.create_user(username='EA1B')
        self.client.force_login(other)
        self.assertEqual(self.client.post(self.url, self.data).status_code, 409)
        self.client.force_login(self.user)
        self.award.is_restricted = True
        self.award.save()
        self.assertEqual(self.client.post(self.url, self.data).status_code, 403)
        self.award.members.add(self.user)
        self.award.is_active = False
        self.award.save()
        self.assertEqual(self.client.post(self.url, self.data).status_code, 409)
        self.award.is_active = True
        self.award.save()
        reserve(self.user, self.award.pk, '40m', 'CW')
        self.assertEqual(self.client.post(self.url, self.data).status_code, 409)
        self.assertFalse(QSO.objects.exists())

    def test_validation(self):
        for change in [
            dict(call=' '),
            dict(call='BAD!'),
            dict(frequency='7.100'),
            dict(token='bad'),
            dict(reservation=''),
        ]:
            self.assertEqual(self.client.post(self.url, {**self.data, **change}).status_code, 400)
        self.assertFalse(QSO.objects.exists())

    def test_repeat_and_last_only(self):
        first = self.client.post(self.url, self.data).json()
        repeat = dict(self.data, token=uuid4().hex)
        now = datetime.now(timezone.utc).replace(microsecond=0)
        from datetime import timedelta

        with patch(
            'coordination.web.live_qso.timezone.now', return_value=now + timedelta(seconds=3)
        ):
            if (now + timedelta(seconds=3)).date() == now.date():
                self.assertEqual(self.client.post(self.url, repeat).json()['error'], 'repeat')
            self.assertEqual(self.client.post(self.url, dict(repeat, repeat='1')).status_code, 200)
        self.assertEqual(QSOUploadBatch.objects.get().inserted, 2)
        self.assertEqual(
            self.client.post(
                self.url, dict(self.data, action='undo', token=first['id'])
            ).status_code,
            409,
        )
