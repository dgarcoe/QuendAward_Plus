import socket
import threading
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase, SimpleTestCase, TransactionTestCase, Client
from django.db import connection, close_old_connections
from django.urls import reverse
from django.utils import timezone

from .dx_cluster import SpotForm
from .dx_transport import send_spot
from .models import Award, DXClusterConfig, DXSpot, Operator, Reservation


class SpotTests(TestCase):
    def setUp(self):
        self.user = Operator.objects.create_user(username='EA1RFI', password='example-test-password')
        self.award = Award.objects.create(name='EG1TEST')
        self.reservation = Reservation.objects.create(award=self.award, operator=self.user,
            band='20m', mode='SSB', started_at=timezone.now())
        self.config = DXClusterConfig.objects.create(pk=1, enabled=True, host='cluster.example.org', port=7300)
        self.client.force_login(self.user)
        self.url = reverse('dx-spot', args=[self.award.pk])
        self.data = {'spotter': 'ea1xyz', 'spotted': 'EG1TEST', 'frequency': '14250.0', 'comment': 'CQ SSB'}

    def confirmation(self):
        response = self.client.post(self.url, self.data)
        self.assertEqual(response.status_code, 200)
        return {**response.context['fields'], 'confirmed': '1'}

    @patch('coordination.dx_cluster.send_spot', return_value=('confirmed', 'El clúster confirmó el spot.'))
    def test_editable_spotter_confirmation_and_replay(self, send):
        response = self.client.get(reverse('award', args=[self.award.pk]))
        self.assertEqual(response.context['dx_form'].initial['spotter'], 'EA1RFI')
        data = self.confirmation()
        send.assert_not_called()
        self.assertEqual(data['spotter'], 'EA1XYZ')
        self.client.post(self.url, data)
        send.assert_called_once()
        row = DXSpot.objects.get()
        self.assertEqual((row.spotter, row.operator_id, row.band, row.mode), ('EA1XYZ', self.user.pk, '20m', 'SSB'))
        self.client.post(self.url, data)
        send.assert_called_once()
        self.assertEqual(DXSpot.objects.count(), 1)

    @patch('coordination.dx_cluster.send_spot')
    def test_confirmation_rechecks_reservation_endpoint_payload_and_access(self, send):
        data = self.confirmation()
        self.client.post(self.url, {**data, 'spotter': 'EA1BAD'})
        self.config.port = 8000
        self.config.save()
        self.client.post(self.url, data)
        data = self.confirmation()
        self.reservation.ended_at = timezone.now()
        self.reservation.save()
        self.client.post(self.url, data)
        self.award.is_restricted = True
        self.award.save()
        self.assertEqual(self.client.post(self.url, data).status_code, 403)
        send.assert_not_called()
        self.assertFalse(DXSpot.objects.exists())

    @patch('coordination.dx_cluster.send_spot', return_value=('unknown', 'Envío sin confirmar.'))
    def test_cooldown_and_result(self, send):
        self.client.post(self.url, self.confirmation())
        self.client.post(self.url, self.confirmation())
        self.assertEqual(send.call_count, 1)
        self.assertEqual(DXSpot.objects.get().status, 'unknown')
        DXSpot.objects.update(created_at=timezone.now()-timedelta(seconds=31))
        self.client.post(self.url, self.confirmation())
        self.assertEqual(send.call_count, 2)

    @patch('coordination.dx_cluster.send_spot')
    def test_invalid_missing_confirmation_disabled_inactive_and_csrf(self, send):
        for data in ({**self.data, 'confirmed': '1'}, {**self.data, 'frequency': 'NaN'},
                     {**self.data, 'comment': 'hello\r\nDX 123 X'}, {**self.data, 'spotter': 'EA1X\n'}):
            self.client.post(self.url, data)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.user)
        self.assertEqual(csrf.post(self.url, self.data).status_code, 403)
        self.config.enabled = False
        self.config.save()
        self.client.post(self.url, self.data)
        self.config.enabled = True
        self.config.save()
        self.award.is_active = False
        self.award.save()
        self.client.post(self.url, self.data)
        send.assert_not_called()

    def test_admin_only_configuration_and_history_isolation(self):
        url = reverse('dx-config')
        self.award.managers.add(self.user)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.user.is_staff = True
        self.user.save()
        self.assertEqual(self.client.post(url, {'enabled': 'on', 'host': 'evil', 'port': 1}).status_code, 403)
        self.user.is_coordinator = True
        self.user.save()
        self.assertEqual(self.client.post(url, {'enabled': 'on', 'host': 'node.example.org', 'port': 8000}).status_code, 302)
        self.config.refresh_from_db()
        self.assertEqual(self.config.host, 'node.example.org')
        self.assertContains(self.client.post(url, {'enabled': 'on', 'host': '', 'port': 65536}), 'Configura el servidor')
        other = Award.objects.create(name='EG2TEST')
        self.assertFalse(self.client.get(reverse('award', args=[other.pk])).context['dx_spots'])

    def test_validation(self):
        for field, value in [('frequency', '0'), ('frequency', '1000000'), ('frequency', '14.123'),
                             ('comment', 'á'), ('comment', 'a'*31), ('spotted', 'EG1 X')]:
            self.assertFalse(SpotForm({**self.data, field: value}).is_valid())
        self.assertTrue(SpotForm({**self.data, 'spotter': 'EA1RFI/P'}).is_valid())


@contextmanager
def fake_cluster(handler):
    errors = []
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen()
        listener.settimeout(3)
        def run():
            try:
                conn, _ = listener.accept()
                with conn:
                    conn.settimeout(3)
                    handler(conn)
            except Exception as exc:
                errors.append(exc)
        thread = threading.Thread(target=run)
        thread.start()
        try:
            yield SimpleNamespace(host='127.0.0.1', port=listener.getsockname()[1])
        finally:
            thread.join(4)
        if errors:
            raise errors[0]


class TransportTests(SimpleTestCase):
    def spot(self):
        return SimpleNamespace(spotter='EA1XYZ', spotted='EG1TEST', frequency=Decimal('14250.0'), comment='CQ SSB')

    def test_telnet_password_and_exact_command(self):
        received = []
        def server(conn):
            conn.sendall(bytes([255, 251, 1]))
            received.append(conn.recv(3))
            conn.sendall(b'login: ')
            stream = conn.makefile('rb')
            received.append(stream.readline())
            conn.sendall(b'Password: ')
            received.append(stream.readline())
            conn.sendall(b'EA1XYZ de NODE >')
            received.append(stream.readline())
            conn.sendall(b'Spot added\r\nEA1XYZ de NODE >')
        with fake_cluster(server) as config:
            self.assertEqual(send_spot(config, self.spot(), 'secret')[0], 'confirmed')
        self.assertEqual(received, [bytes([255, 254, 1]), b'EA1XYZ\r\n', b'secret\r\n', b'DX 14250.0 EG1TEST CQ SSB\r\n'])

    def test_rejection_unknown_and_disconnect_after_command(self):
        for response, status in [(b'Invalid frequency\r\nNODE >', 'failed'), (b'NODE >', 'unknown'), (b'', 'unknown')]:
            def server(conn):
                stream = conn.makefile('rb')
                conn.sendall(b'Callsign: ')
                stream.readline()
                conn.sendall(b'NODE >')
                stream.readline()
                if response:
                    conn.sendall(response)
                stream.close()
            with fake_cluster(server) as config:
                self.assertEqual(send_spot(config, self.spot())[0], status)

    def test_missing_password_does_not_send_dx(self):
        def server(conn):
            stream = conn.makefile('rb')
            conn.sendall(b'login: ')
            stream.readline()
            conn.sendall(b'Password: ')
            self.assertEqual(stream.readline(), b'')
            stream.close()
        with fake_cluster(server) as config:
            self.assertEqual(send_spot(config, self.spot())[0], 'failed')


class ConcurrentSpotTests(TransactionTestCase):
    @patch('coordination.dx_cluster.send_spot', return_value=('confirmed', 'Spot confirmado.'))
    def test_simultaneous_confirmation_sends_once(self, send):
        if connection.vendor != 'postgresql':
            self.skipTest('Requires PostgreSQL')
        from concurrent.futures import ThreadPoolExecutor
        user = Operator.objects.create_user(username='EA1RACE')
        award = Award.objects.create(name='EG1RACE')
        Reservation.objects.create(award=award, operator=user, band='20m', mode='SSB', started_at=timezone.now())
        DXClusterConfig.objects.create(pk=1, enabled=True, host='node.example.org', port=7300)
        clients = [Client(), Client()]
        for client in clients:
            client.force_login(user)
        url = reverse('dx-spot', args=[award.pk])
        response = clients[0].post(url, {'spotter': 'EA1RACE', 'spotted': 'EG1RACE', 'frequency': '14250.0', 'comment': ''})
        data = {**response.context['fields'], 'confirmed': '1'}
        barrier = threading.Barrier(2)
        def attempt(client):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return client.post(url, data).status_code
            finally:
                close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(list(pool.map(attempt, clients)), [302, 302])
        self.assertEqual(DXSpot.objects.count(), 1)
        send.assert_called_once()
