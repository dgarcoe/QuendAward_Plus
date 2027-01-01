from datetime import date
from io import BytesIO
from uuid import uuid4

from django.test import TestCase
from django.urls import reverse
from PIL import Image

from .models import Award, Diploma, Operator, QSO, QSLCard


class PublicResultsTests(TestCase):
    def setUp(self):
        award = Award.objects.create(name='EG1TEST')
        operator = Operator.objects.create(username='EA1ABC')
        self.card = QSLCard.objects.create(award=award, enabled=True, public_title='Vigo')
        Diploma.objects.create(award=award, name='Bronce', enabled=True)
        QSO.objects.create(award=award, operator=operator, call='EA1XYZ', band='20m',
                           mode='SSB', batch_id=uuid4(), qso_date=date(2026, 12, 31), time_on='12:30')
        self.lookup = {'call':'EA1XYZ', 'day':'2026-12-31'}
        self.url = reverse('qsl-callsign', args=[award.name])

    def test_preview_requires_matching_date_and_does_not_count_as_download(self):
        params = dict(self.lookup, format='PREVIEW', design=str(self.card.pk))
        denied = self.client.post(self.url, dict(params, day='2026-12-30'))
        self.assertNotEqual(denied['Content-Type'], 'image/jpeg')
        result = self.client.post(self.url, params)
        self.assertEqual(result['Content-Type'], 'image/jpeg')
        self.assertEqual(Image.open(BytesIO(result.content)).size, (792,1020))
        self.assertFalse(self.card.daily_downloads.exists())

    def test_switch_and_progress(self):
        url = reverse('diploma-public', args=['EG1TEST'])
        self.assertContains(self.client.post(self.url, self.lookup), f'action="{url}"')
        response = self.client.post(url, self.lookup)
        self.assertContains(response, f'action="{self.url}"')
        self.assertContains(response, 'Vigo')
        self.assertContains(response, 'progress-strip')
        self.assertContains(response, 'name="download"')
