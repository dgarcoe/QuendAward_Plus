from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep

from django.db import connections
from django.test import TransactionTestCase, override_settings, skipUnlessDBFeature
from django.utils import timezone

from .models import RenderTicket
from .render_queue import render_slot


@skipUnlessDBFeature('has_select_for_update_nowait')
@override_settings(PUBLIC_RENDER_SLOTS=1, PUBLIC_QUEUE_SIZE=2, PUBLIC_QUEUE_SECONDS=8)
class RenderQueueTests(TransactionTestCase):
    def test_fifo_overflow_and_expiry(self):
        order = []
        RenderTicket.objects.create(expires_at=timezone.now())

        def download(number):
            try:
                with render_slot() as acquired:
                    if acquired:
                        order.append(number)
                    return acquired
            finally:
                connections.close_all()

        with ThreadPoolExecutor(3) as pool:
            with render_slot() as active:
                self.assertTrue(active)
                jobs = []
                for number in (1, 2):
                    jobs.append(pool.submit(download, number))
                    deadline = monotonic() + 3
                    while RenderTicket.objects.count() != number:
                        self.assertLess(monotonic(), deadline)
                        sleep(0.01)
                self.assertFalse(pool.submit(download, 3).result(timeout=2))
                self.assertEqual(order, [])
            self.assertTrue(all(job.result() for job in jobs))
        self.assertEqual(order, [1, 2])
        self.assertFalse(RenderTicket.objects.exists())
