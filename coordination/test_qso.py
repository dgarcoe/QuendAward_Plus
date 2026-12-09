from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from datetime import date, time
import uuid
from .models import Award, Operator, QSO, QSOUploadBatch

ADIF = b'<adif_ver:5>3.1.4<eoh><call:6>EA1ABC<band:3>20m<mode:3>SSB<qso_date:8>20261209<time_on:6>120000<freq:6>14.250<eor><call:6>EA1BAD<eor>'

class QSOTests(TestCase):
    def setUp(self):
        self.user = Operator.objects.create_user(username='EA1TEST')
        self.manager = Operator.objects.create_user(username='EA1MGR')
        self.award = Award.objects.create(name='EG1QSO')
        self.award.managers.add(self.manager)
        self.url = reverse('qso-log', args=[self.award.pk])
        self.client.force_login(self.user)

    def test_import_duplicate_stats_export_and_undo(self):
        response = self.client.post(self.url, {'file': SimpleUploadedFile('test.adi', ADIF)})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(QSO.objects.count(), 1)
        batch = QSOUploadBatch.objects.get()
        self.assertEqual((batch.parsed, batch.inserted, batch.invalid), (2, 1, 1))
        self.client.post(self.url, {'file': SimpleUploadedFile('again.adi', ADIF)})
        self.assertEqual(QSO.objects.count(), 1)
        page = self.client.get(self.url)
        self.assertContains(page, 'Indicativos únicos')
        self.assertContains(page, 'Actividad por hora (UTC)')
        self.assertEqual(page.context['charts']['hours'][12]['count'], 1)
        export = self.client.get(reverse('qso-export', args=[self.award.pk]))
        self.assertContains(export, '<call:6>EA1ABC')
        self.client.post(reverse('qso-batch-delete', args=[self.award.pk, batch.token]))
        self.assertEqual(QSO.objects.count(), 0)

    def test_manager_can_undo_other_operator_batch(self):
        self.client.post(self.url, {'file': SimpleUploadedFile('test.adi', ADIF)})
        batch = QSOUploadBatch.objects.get()
        self.client.force_login(self.manager)
        self.client.post(reverse('qso-batch-delete', args=[self.award.pk, batch.token]))
        self.assertFalse(QSO.objects.exists())

    def test_heatmap_uses_one_color_per_cell_scaled_by_count(self):
        for index, mode in enumerate(('SSB', 'SSB', 'FT8')):
            QSO.objects.create(award=self.award, operator=self.user, call=f'EA1A{index}', band='20m', mode=mode,
                qso_date=date(2026, 12, 9), time_on=time(12, index), batch_id=uuid.uuid4())
        response = self.client.get(self.url, {'section': 'matrix'})
        row = next(item for item in response.context['matrix'] if item['band'] == '20m')
        cells = {item['mode']: item for item in row['cells']}
        self.assertNotEqual(cells['SSB']['color'], cells['FT8']['color'])
        self.assertEqual(response.context['matrix_max'], 2)
        self.assertNotContains(response, 'linear-gradient(90deg')

    def test_dxcc_bars_are_scaled_to_largest_entity(self):
        for index, call in enumerate(('EA1AAA', 'EA2BBB', 'DL1AAA')):
            QSO.objects.create(award=self.award, operator=self.user, call=call, band='20m', mode='SSB',
                qso_date=date(2026, 12, 9), time_on=time(13, index), batch_id=uuid.uuid4())
        response = self.client.get(self.url, {'section': 'dxcc'})
        self.assertEqual(response.context['dxcc'][0]['entity'], 'Spain')
        self.assertEqual(response.context['dxcc'][0]['percent'], 100)
        self.assertEqual(response.context['dxcc'][1]['percent'], 50)
        self.assertAlmostEqual(sum(item['percent'] for item in response.context['dxcc'][0]['prefixes']), 100)
        self.assertContains(response, 'data-chart="matrix"')
        self.assertContains(response, 'plotly-3.3.0.min.js')
