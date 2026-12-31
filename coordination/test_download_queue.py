import json
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

from django.test import RequestFactory, TestCase
from django.utils import timezone

from .models import RenderTicket
from .render_queue import _tracking_key, position
from .request_limits import retry_response


class QueueStatusTests(TestCase):
    def test_only_busy_response_allows_retry(self):
        self.assertNotIn('X-Download-Queue', retry_response(30))
        busy = retry_response(3, status=503)
        self.assertEqual(busy['X-Download-Queue'], 'busy')
        self.assertEqual(busy['Retry-After'], '3')

    def test_position_is_private_and_skips_expired_tickets(self):
        request = RequestFactory().get('/', HTTP_X_DOWNLOAD_ID=str(uuid4()))
        request.session = SimpleNamespace(session_key='owner')
        now = timezone.now()
        expiry = now + timedelta(seconds=20)
        RenderTicket.objects.create(expires_at=now - timedelta(seconds=1))
        first = RenderTicket.objects.create(expires_at=expiry)
        mine = RenderTicket.objects.create(expires_at=expiry, tracking_key=_tracking_key(request))

        def ahead():
            return json.loads(position(request).content)['ahead']

        self.assertEqual(ahead(), 1)
        request.session.session_key = 'another'
        self.assertIsNone(ahead())
        request.session.session_key = 'owner'
        first.delete()
        self.assertEqual(ahead(), 0)
        mine.delete()
        self.assertIsNone(ahead())
