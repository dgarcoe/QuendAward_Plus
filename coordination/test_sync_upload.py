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
            name="QuendaSync", client_id="quendasync", client_type="public", authorization_grant_type="authorization-code"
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

    def beat(self, user=None, scope="reservations qso_write", hz=14250000, mode="SSB"):
        token = AccessToken.objects.create(
            user=user or self.user, application=self.app, token=uuid4().hex,
            expires=timezone.now() + timedelta(minutes=5), scope=scope,
        )
        return self.client.post(reverse("oauth2_provider:presence"),
                                dict(reservation=self.slot.pk, hz=hz, mode=mode),
                                secure=True, HTTP_AUTHORIZATION="Bearer " + token.token)

    def test_presence(self):
        self.assertEqual(self.beat(scope="reservations").status_code, 403)
        self.assertEqual(self.beat(user=Operator.objects.create(username="OTHER")).status_code, 409)
        self.assertEqual(self.beat(hz=7125000).status_code, 400)
        self.assertEqual(self.beat(mode="CW").status_code, 400)
        self.assertEqual(self.beat().status_code, 200)
        self.slot.refresh_from_db()
        self.assertEqual(self.slot.sync_hz, 14250000)
        self.assertEqual(self.beat(hz=0).status_code, 200)
        self.slot.refresh_from_db()
        self.assertIsNone(self.slot.sync_hz)
        self.assertIsNotNone(self.slot.sync_seen_at)
        self.slot.ended_at = timezone.now()
        self.slot.save()
        self.assertEqual(self.beat().status_code, 409)
        self.assertFalse(QSO.objects.exists())

    def test_matrix_expiry(self):
        from types import SimpleNamespace
        from coordination.web.panel import activity_snapshot

        request = SimpleNamespace(user=self.user, LANGUAGE_CODE="es")
        def snapshot():
            rows, revision = activity_snapshot(request, self.award)
            return rows[0], revision

        _, offline = snapshot()
        self.assertEqual(self.beat().status_code, 200)
        row, live = snapshot()
        self.assertTrue(row.sync_online)
        self.assertEqual(row.sync_khz, "14250.00")
        self.assertNotEqual(live, offline)
        self.beat()
        self.assertEqual(snapshot()[1], live)
        self.beat(hz=14251000)
        self.assertNotEqual(snapshot()[1], live)
        Reservation.objects.filter(pk=self.slot.pk).update(sync_seen_at=timezone.now()-timedelta(seconds=60))
        row, revision = snapshot()
        self.assertFalse(row.sync_online)
        self.assertEqual(row.sync_khz, "")
        self.assertEqual(revision, offline)

    def test_disabled_award(self):
        self.award.sync_disabled = True
        self.award.save()
        self.assertEqual(self.beat().status_code, 409)
        self.assertEqual(self.post().json()["error"], "disabled")
        self.assertFalse(QSO.objects.exists())

    def test_origin(self):
        self.assertEqual(self.post(origin="unknown").status_code, 400)
        self.assertEqual(self.post(origin="JTDX").status_code, 201)
        self.assertEqual(QSO.objects.get().origin, "JTDX")

    def test_device_isolation(self):
        from oauth2_provider.models import RefreshToken
        from .models import SyncDevice

        def link():
            access = AccessToken.objects.create(
                user=self.user, application=self.app, token=uuid4().hex,
                expires=timezone.now() + timedelta(minutes=5), scope="profile reservations qso_write",
            )
            RefreshToken.objects.create(user=self.user, application=self.app, token=uuid4().hex,
                                        access_token=access, token_family=uuid4())
            auth = {"HTTP_AUTHORIZATION": "Bearer " + access.token}
            response = self.client.get(reverse("oauth2_provider:station"), secure=True, **auth)
            return response.json()["device"], auth

        first, headers = link()
        second, other_headers = link()
        self.assertNotEqual(first, second)
        self.client.post(reverse("oauth2_provider:upload"), self.data, secure=True, **headers)
        self.assertEqual(SyncDevice.objects.get(pk=first).last_qso.call, "EA2ABC")
        url = reverse("oauth2_provider:devices")
        self.client.force_login(Operator.objects.create(username="OTHER"))
        action = {"device": first, "action": "revoke"}
        self.assertEqual(self.client.post(url, action, secure=True).status_code, 404)
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(url, action, secure=True).status_code, 302)
        endpoint = reverse("oauth2_provider:station")
        self.assertEqual(self.client.get(endpoint, secure=True, **headers).status_code, 403)
        self.assertEqual(self.client.get(endpoint, secure=True, **other_headers).json()["device"], second)

    def test_authenticated_download(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from .sync_devices import package
        url = reverse("oauth2_provider:download")
        with TemporaryDirectory() as folder, self.settings(BASE_DIR=Path(folder)):
            self.assertEqual(self.client.get(url, secure=True).status_code, 302)
            self.client.force_login(self.user)
            self.assertEqual(self.client.get(url, secure=True).status_code, 404)
            package().write_bytes(b"test")
            response = self.client.get(url, secure=True)
            self.assertEqual(b"".join(response.streaming_content), b"test")

    def manage(self, action=None, **changes):
        token = AccessToken.objects.create(
            user=self.user, application=self.app, token=uuid4().hex,
            expires=timezone.now() + timedelta(minutes=5), scope="qso_write reservations qso_manage",
        )
        auth = {"secure": True, "HTTP_AUTHORIZATION": "Bearer " + token.token}
        if action is None:
            return self.client.get(reverse("oauth2_provider:ledger"), {"station": "EG1TEST"}, **auth).json()
        return self.client.post(reverse("oauth2_provider:correct"), dict(self.data, action=action, **changes), **auth)

    def test_delayed_upload(self):
        self.slot.ended_at = timezone.now() - timedelta(seconds=10)
        self.slot.save()
        self.assertEqual(self.post().status_code, 201)
        self.assertEqual(self.post().status_code, 200)
        after = (timezone.now() - timedelta(seconds=4)).strftime("%Y-%m-%dT%H:%M:%S")
        self.assertEqual(self.post(event_id=str(uuid4()), utc=after).json()["error"], "stale")
        self.assertEqual(QSO.objects.count(), 1)

    def test_correction_conflict_and_deletion(self):
        self.assertEqual(self.post().status_code, 201)
        version = self.manage()["rows"][0]["version"]
        self.assertEqual(self.manage("replace", version=version, call="EA3TEST").status_code, 200)
        self.assertEqual(QSO.objects.get().call, "EA3TEST")
        self.assertEqual(self.manage("delete", version=version, confirm="delete").status_code, 409)
        updated = self.manage()["rows"][0]["version"]
        self.assertEqual(self.manage("delete", version=updated).status_code, 400)
        self.assertEqual(self.manage("delete", version=updated, confirm="delete").status_code, 200)
        self.assertFalse(QSO.objects.exists())
        self.assertFalse(QSOUploadBatch.objects.exists())
        self.assertEqual(self.post().json()["error"], "deleted")
        self.assertEqual(len(self.manage()["removed"]), 1)

    def test_correction_cannot_change_reservation(self):
        self.post()
        version = self.manage()["rows"][0]["version"]
        self.assertEqual(self.manage("replace", version=version, band="40m").status_code, 409)
        self.assertEqual(self.manage("replace", version=version, frequency="7.125").status_code, 400)
        self.assertEqual(self.manage("delete", version=version, event_id=str(uuid4()),
                                     confirm="delete").status_code, 409)
        self.assertEqual(QSO.objects.count(), 1)
