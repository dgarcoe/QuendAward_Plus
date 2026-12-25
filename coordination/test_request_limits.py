from concurrent.futures import ThreadPoolExecutor
from datetime import date, time, timedelta
from threading import Barrier, Event
from unittest.mock import patch
from uuid import uuid4

from django.db import connections
from django.test import (
    Client,
    TestCase,
    TransactionTestCase,
    override_settings,
    skipUnlessDBFeature,
)
from django.urls import reverse
from django.utils import timezone

from .models import QSO, Award, Diploma, Operator, QSLCard, RequestCounter
from .render_queue import render_slot
from .request_limits import consume


class QuotaTests(TestCase):
    def setUp(self):
        award = Award.objects.create(name='EG1LIMIT')
        self.card = QSLCard.objects.create(award=award, enabled=True)
        self.category = Diploma.objects.create(award=award, name='Oro', enabled=True)
        QSO.objects.create(
            operator=Operator.objects.create_user(username='EA1A'),
            award=award,
            call='EA1XYZ',
            band='20m',
            mode='SSB',
            batch_id=uuid4(),
            time_on=time(12),
            qso_date=date(2026, 1, 1),
        )
        self.qsl = reverse('qsl-callsign', args=[award.name])
        self.diploma = reverse('diploma-public', args=[award.name])
        self.query = dict(call='EA1XYZ', day='2026-01-01')

    @override_settings(LOGIN_PAIR_LIMIT=1, LOGIN_ACCOUNT_LIMIT=2)
    def test_login_normalization_and_admin_isolation(self):
        login = reverse('login')
        self.client.post(login, {'username': ' EA1XYZ '})
        response = Client().post(login, {'username': 'ea1xyz'})
        self.assertEqual(response.status_code, 429)
        self.assertTrue(0 < int(response['Retry-After']) <= 60)
        self.assertNotEqual(
            Client().post(login, {'username': 'EA1XYZ'}, REMOTE_ADDR='192.0.2.1').status_code, 429
        )
        self.assertEqual(
            Client().post(login, {'username': 'EA1XYZ'}, REMOTE_ADDR='192.0.2.2').status_code, 429
        )
        admin = reverse('admin:login')
        self.assertNotEqual(self.client.post(admin, {'username': 'EA1XYZ'}).status_code, 429)
        self.assertEqual(self.client.post(admin, {'username': 'EA1XYZ'}).status_code, 429)

    def test_failed_login_log_does_not_contain_credentials(self):
        with self.assertLogs('coordination.request_limits', level='WARNING') as logs:
            self.client.post(
                reverse('login'), {'username': 'EA1UNKNOWN', 'password': 'private-test-value'}
            )
        self.assertIn('Authentication failed', logs.output[0])
        self.assertNotIn('private-test-value', str(logs.output))
        self.assertNotIn('EA1UNKNOWN', str(logs.output))

    @override_settings(LOGIN_IP_LIMIT=1)
    def test_ip_limit_covers_multiple_accounts(self):
        self.client.post(reverse('login'), {'username': 'EA1A'})
        self.assertEqual(self.client.post(reverse('login'), {'username': 'EA1B'}).status_code, 429)

    @override_settings(PUBLIC_QUERY_LIMIT=1, TRUST_REAL_IP=False)
    def test_shared_lookup_budget_and_proxy(self):
        self.assertEqual(self.client.post(self.qsl, self.query).status_code, 200)
        other = Client(HTTP_X_REAL_IP='192.0.2.1')
        self.assertEqual(other.post(self.diploma, self.query).status_code, 429)
        with override_settings(TRUST_REAL_IP=True):
            self.assertEqual(other.post(self.diploma, self.query).status_code, 200)
            self.assertEqual(other.post(self.qsl, self.query).status_code, 429)

    @override_settings(PUBLIC_DOWNLOAD_LIMIT=1)
    def test_download_limits_cover_formats_and_aliases(self):
        self.assertEqual(
            self.client.post(self.qsl, dict(self.query, format='FRONT')).status_code, 200
        )
        alias = reverse('qsl-public', args=[self.card.token])
        self.assertEqual(Client().post(alias, dict(self.query, format='PDF')).status_code, 429)
        query = dict(self.query, download=self.category.pk)
        self.assertEqual(self.client.post(self.diploma, query).status_code, 200)
        self.assertEqual(Client().post(self.diploma, query).status_code, 429)
        self.card.refresh_from_db()
        self.assertEqual(self.card.downloads, 1)
        self.assertEqual(self.category.issues.get().downloads, 1)

    def test_contact_removed_while_waiting(self):
        def remove_contact():
            QSO.objects.all().delete()
            return True

        with patch('coordination.qsl.render_slot') as slot:
            slot.return_value.__enter__.side_effect = remove_contact
            result = self.client.post(self.qsl, dict(self.query, format='JPEG'))
            slot.return_value.__enter__.assert_called_once()
            self.assertNotIn('Content-Disposition', result)
            self.assertFalse(QSO.objects.exists())
            self.card.refresh_from_db()
            self.assertEqual(self.card.downloads, 0)

    def test_busy_render_does_not_issue_or_increment(self):
        for module, url, data in [
            ('qsl', self.qsl, {'format': 'JPEG'}),
            ('diplomas', self.diploma, {'download': self.category.pk}),
        ]:
            with patch(f'coordination.{module}.render_slot') as slot:
                slot.return_value.__enter__.return_value = False
                result = self.client.post(url, {**self.query, **data})
                self.assertEqual(result.status_code, 503)
                self.assertEqual(result['Retry-After'], '3')
        self.card.refresh_from_db()
        self.assertEqual(self.card.downloads, 0)
        self.assertFalse(self.category.issues.exists())

    def test_expiry_without_extending_window(self):
        now = timezone.now()
        for delta, expected in [(0, 0), (1, 59), (59, 1), (60, 0)]:
            with patch(
                'coordination.request_limits.timezone.now',
                return_value=now + timedelta(seconds=delta),
            ):
                self.assertEqual(consume('test', 'EA1A', 1, 60), expected)
        self.assertNotIn('EA1A', RequestCounter.objects.get().key)


@skipUnlessDBFeature('has_select_for_update_nowait')
class SharedLimitTests(TransactionTestCase):
    def test_counter_serializes_concurrent_clients(self):
        barrier = Barrier(5, timeout=10)

        def attempt(_):
            try:
                barrier.wait()
                return consume('lookup', '192.0.2.5', 2, 60)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(5) as pool:
            self.assertEqual(list(pool.map(attempt, range(5))).count(0), 2)

    @override_settings(PUBLIC_RENDER_SLOTS=1, PUBLIC_QUEUE_SECONDS=0.15)
    def test_slot_released_on_error(self):
        ready, done, released, finish = Event(), Event(), Event(), Event()

        def render():
            try:
                with render_slot() as acquired:
                    self.assertTrue(acquired)
                    ready.set()
                    done.wait(10)
                    raise ValueError('render failed')
            except ValueError:
                released.set()
                finish.wait(10)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(1) as pool:
            job = pool.submit(render)
            try:
                self.assertTrue(ready.wait(10))
                with render_slot() as acquired:
                    self.assertFalse(acquired)
            finally:
                done.set()
            try:
                self.assertTrue(released.wait(10))
                with render_slot() as again:
                    self.assertTrue(again)
            finally:
                finish.set()
            job.result()
