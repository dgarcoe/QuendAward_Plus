from datetime import timedelta
from uuid import uuid4

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from oauth2_provider.models import AccessToken, Application

from .models import Award, Operator, QSO, QSOUploadBatch, Reservation


class SyncUploadTests(TestCase):
    def setUp(self):
        self.user = Operator.objects.create(username="EA1TEST")
        self.award = Award.objects.create(name="EG1TEST")
        self.slot = Reservation.objects.create(
            award=self.award, operator=self.user, band="20m", mode="SSB",
            started_at=timezone.now() - timedelta(minutes=5),
        )
        self.app = Application.objects.create(
            name="QuendaSync", client_type="public", authorization_grant_type="authorization-code"
        )
        self.data = dict(reservation=self.slot.pk, station="EG1TEST", band="20m",
                         mode="SSB", frequency="14.234", call="EA2ABC", event_id=str(uuid4()),
                         utc=(timezone.now() - timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%S"))

    def post(self, user=None, scope="qso_write", **changes):
        token = AccessToken.objects.create(
            user=user or self.user, application=self.app, token=uuid4().hex,
            expires=timezone.now() + timedelta(minutes=5), scope=scope,
        )
        return self.client.post(reverse("oauth2_provider:upload"), dict(self.data, **changes),
                                secure=True, HTTP_AUTHORIZATION="Bearer " + token.token)

    def test_exact_retry_after_release(self):
        self.assertEqual(self.post().status_code, 201)
        self.slot.ended_at = timezone.now()
        self.slot.save()
        self.assertEqual(self.post().status_code, 200)
        self.assertEqual(self.post(event_id=str(uuid4())).status_code, 409)
        self.assertEqual(QSO.objects.count(), 1)
        self.assertEqual(QSOUploadBatch.objects.get().inserted, 1)

    def test_authorization_and_reservation(self):
        self.assertEqual(self.post(scope="profile reservations").status_code, 403)
        other = Operator.objects.create(username="EA2TEST")
        self.assertEqual(self.post(user=other).status_code, 409)
        self.assertEqual(self.post(frequency="7.125").status_code, 400)
        self.assertEqual(self.post(mode="CW").status_code, 409)
        self.assertEqual(self.post(utc="2000-01-01T00:00:00").status_code, 409)
        self.assertFalse(QSO.objects.exists())
