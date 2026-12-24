from concurrent.futures import ThreadPoolExecutor
from datetime import date, time
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.db import connection, connections, transaction
from django.http import HttpResponse
from django.test import RequestFactory, TransactionTestCase, skipUnlessDBFeature
from django.urls import reverse

from .diplomas import download
from .models import Award, Diploma, Operator, QSO


class DiplomaTransactions(TransactionTestCase):
    def setUp(self):
        self.award = Award.objects.create(name='EG1PDF')
        self.operator = Operator.objects.create_user(username='EA1MAN')
        self.award.managers.add(self.operator)
        self.category = Diploma.objects.create(award=self.award, name='Bronce', enabled=True)
        for call in ['EA1A', 'EA1B']:
            QSO.objects.create(
                operator=self.operator,
                award=self.award,
                call=call,
                batch_id=uuid4(),
                qso_date=date(2026, 1, 1),
                time_on=time(12),
                band='20m',
                mode='CW',
            )

    def fetch(self, call):
        return download(RequestFactory().get('/'), self.award, self.category.pk, call, '')

    def test_failed_pdf_keeps_number_without_counting_a_download(self):
        with patch('coordination.diplomas.certificate', side_effect=OSError):
            with self.assertRaises(OSError):
                self.fetch('EA1A')
        issue = self.category.issues.get()
        self.assertEqual(issue.downloads, 0)
        self.assertEqual(self.fetch('EA1A').status_code, 200)
        retry = self.category.issues.get()
        self.assertEqual(
            (retry.token, retry.serial, retry.downloads), (issue.token, issue.serial, 1)
        )

    def test_preview_and_download_render_outside_atomic_block(self):
        def render(*args):
            self.assertFalse(connection.in_atomic_block)
            return HttpResponse(b'pdf')

        self.client.force_login(self.operator)
        with patch('coordination.diplomas.certificate', side_effect=render) as renderer:
            self.client.post(
                reverse('diploma-manage', args=[self.award.pk]),
                dict(name='Plata', minimum=3, bands=1, modes=1, action='preview'),
            )
            self.fetch('EA1A')
            self.assertEqual(renderer.call_count, 2)

    @skipUnlessDBFeature('has_select_for_update_nowait')
    def test_concurrent_downloads_release_activity_before_rendering(self):
        ready = Barrier(4, timeout=15)

        def render(*args):
            ready.wait()
            ready.wait()
            return HttpResponse(b'pdf')

        def worker(call):
            try:
                return self.fetch(call).status_code
            finally:
                connections.close_all()

        with (
            patch('coordination.diplomas.certificate', side_effect=render),
            ThreadPoolExecutor(3) as pool,
        ):
            futures = [pool.submit(worker, call) for call in ('EA1A', 'EA1A', 'EA1B')]
            ready.wait()
            try:
                with transaction.atomic():
                    Award.objects.select_for_update(nowait=True).get(pk=self.award.pk)
            finally:
                ready.wait()
            self.assertEqual([f.result() for f in futures], [200, 200, 200])
        issues = self.category.issues
        self.assertCountEqual(issues.values_list('serial', flat=True), [1, 2])
        self.assertEqual(dict(issues.values_list('call', 'downloads')), {'EA1A': 2, 'EA1B': 1})
