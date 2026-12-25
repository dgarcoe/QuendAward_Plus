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
        page = self.client.get(self.url, {'view': 'stats'})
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

    def test_cty_lookup(self):
        from .dxcc import resolve
        self.assertEqual(resolve("EA8/EA1RFI"), ("Canary Islands", "EA8"))
        self.assertEqual(resolve("EA1RFI/P"), ("Spain", "EA1"))
        self.assertEqual(resolve("K1ABC"), ("United States", "K1"))
        self.assertEqual(resolve("KH6ABC")[0], "Hawaii")
        self.assertEqual(resolve("9M4SDX")[0], "Spratly Islands")
        self.assertEqual(resolve("EA1RFI/MM")[0], "Other / unknown")

    def test_matrix_includes_external_modes(self):
        for minute in (1, 2):
            QSO.objects.create(award=self.award, operator=self.user, call="EA1AAA", band="23cm", mode="Q65",
                qso_date=date(2026, 12, 9), time_on=time(13, minute), batch_id=uuid.uuid4())
        data = self.client.get(self.url).context["qso_chart_data"]
        self.assertEqual(data["dxcc"][0]["total"], 2)
        self.assertEqual(data["matrix"][0]["band"], "23cm")
        self.assertEqual(next(c["count"] for c in data["matrix"][0]["cells"] if c["mode"] == "Q65"), 2)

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

    def test_delegated_log_and_scope(self):
        self.client.force_login(self.manager)
        self.client.post(self.url, {'upload_for': self.user.pk, 'file': SimpleUploadedFile('own.adi', ADIF)})
        self.client.post(self.url, {'file': SimpleUploadedFile('private.adi', ADIF.replace(b'EA1ABC', b'EA2ABC'))})
        export = reverse('qso-export', args=[self.award.pk])
        self.assertEqual(self.client.get(self.url).context['qso_count'], 2)
        self.assertContains(self.client.get(export), '<operator:7>EA1TEST')
        self.assertContains(self.client.get(export), '<station_callsign:6>EG1QSO')
        self.assertNotContains(self.client.get(export, {'operator': self.user.pk}), 'EA2ABC')
        self.client.force_login(self.user)
        page = self.client.get(self.url)
        self.assertNotContains(page, 'private.adi')
        self.assertEqual(page.context['qso_count'], 2)
        self.assertContains(page, 'EA2ABC')
        self.assertEqual(page.context['export_count'], 1)
        self.assertNotContains(page, 'plotly-3.3.0.min.js')
        stats = self.client.get(self.url, {'view':'stats'})
        self.assertEqual(stats.context['qso_count'], 2)
        self.assertContains(stats, 'data-save="all"')
        self.assertNotContains(stats,'data-scope="EA1TEST"')
        self.assertEqual(self.client.get(self.url, {'operator':self.manager.pk}).context['qso_count'], 1)
        manage = self.client.get(self.url, {'view':'manage'})
        self.assertNotContains(manage,'private.adi')
        self.assertContains(manage,'own.adi')
        self.assertNotContains(manage,'name="upload_for"')
        self.assertNotContains(manage,reverse('qso-clear',args=[self.award.pk]))
        batch = QSOUploadBatch.objects.get(operator=self.manager)
        delete = reverse('qso-batch-delete',args=[self.award.pk,batch.token])
        self.assertEqual(self.client.post(delete).status_code,403)
        self.assertEqual(QSO.objects.count(),2)
        self.assertNotContains(self.client.get(export), 'EA2ABC')
        self.assertNotContains(self.client.get(export, {'operator': self.manager.pk}), 'EA2ABC')
        self.assertEqual(self.client.post(self.url, {'upload_for': self.manager.pk}).status_code, 403)

    def test_own_import_history_is_paginated_and_private(self):
        for i in range(21):
            QSOUploadBatch.objects.create(award=self.award, operator=self.user, filename=f'log-{i}.adi',token=uuid.uuid4())
        QSOUploadBatch.objects.create(award=self.award,operator=self.manager,filename='hidden.adi',token=uuid.uuid4())
        response = self.client.get(self.url, {'view':'manage','batch_page':2})
        self.assertContains(response, 'log-0.adi')
        self.assertNotContains(response, 'hidden.adi')
        self.assertEqual(response.context['batches'].paginator.count,21)

    def test_restricted_read_access(self):
        self.award.is_restricted = True
        self.award.save()
        for url in (self.url, self.url+'?view=stats', self.url+'?view=manage',
                    reverse('qso-export',args=[self.award.pk]),reverse('statistics',args=[self.award.pk])):
            self.assertEqual(self.client.get(url).status_code,403)
        self.award.members.add(self.user)
        self.assertEqual(self.client.get(self.url).status_code,200)
        self.assertEqual(self.client.get(self.url, {'view':'stats'}).status_code,200)

    def test_restricted_upload_requires_membership(self):
        self.award.is_restricted = True
        self.award.save()
        self.client.force_login(self.manager)
        def upload():
            return self.client.post(self.url, {'upload_for': self.user.pk,
                                              'file': SimpleUploadedFile('log.adi', ADIF)})
        self.assertIn('upload_for', upload().context['form'].errors)
        self.assertFalse(QSO.objects.exists())
        self.award.members.add(self.user)
        upload()
        self.assertEqual(QSO.objects.get().operator, self.user)

    def test_adif_upload_size_boundary(self):
        from .models import QSOImportJob

        limit = 20 * 1024 * 1024
        data = ADIF.ljust(limit)
        accepted = self.client.post(self.url, {'file': SimpleUploadedFile('limit.adi', data)})
        self.assertRedirects(accepted, self.url, fetch_redirect_response=False)
        self.assertEqual(QSOImportJob.objects.values_list('size', flat=True).get(), limit)
        rejected = self.client.post(self.url, {'file': SimpleUploadedFile('large.adif', data + b' ')})
        self.assertContains(rejected, 'El archivo no puede superar 20 MB.')
        self.assertEqual(QSOImportJob.objects.count(), 1)

    def test_large_import_resumes_and_reports_progress(self):
        from .models import QSOImportJob
        from .qso_import import process_job
        data = ADIF + (ADIF.split(b'<eoh>')[1] * 2400)
        response = self.client.post(self.url, {'file': SimpleUploadedFile('large.adi', data)})
        self.assertRedirects(response, self.url)
        job = QSOImportJob.objects.get()
        status = reverse('qso-progress', args=[self.award.pk, job.batch.token])
        self.assertContains(self.client.get(self.url), status)
        self.assertFalse(self.client.get(status).json()['done'])
        process_job(job.pk)
        self.assertEqual(self.client.get(status).json(), {
            'done': True, 'failed': False, 'percent': 100, 'inserted': 1,
            'duplicates': 2400, 'invalid': 2401,
        })

    def test_frequency_only_and_explicit_band(self):
        from .adif import parse
        data = ADIF.decode().replace('<band:3>20m', '').replace('<freq:6>14.250', '<freq:4>1240')
        self.assertEqual(next(parse(data))['band'], '23cm')
        self.assertEqual(next(parse(data.replace('<freq:', '<band:3>40m<freq:')))['band'], '40m')
        self.assertEqual(list(parse(data.replace('1240', '1200'))), [])

    def test_clear_requires_manager_and_exact_award(self):
        self.client.post(self.url, {'file': SimpleUploadedFile('test.adi', ADIF)})
        other = Award.objects.create(name='EG2QSO')
        self.client.post(reverse('qso-log', args=[other.pk]), {'file': SimpleUploadedFile('other.adi', ADIF)})
        url = reverse('qso-clear', args=[self.award.pk])
        self.assertEqual(self.client.post(url, {'confirm': self.award.name}).status_code, 403)
        self.client.force_login(self.manager)
        self.client.post(url, {'confirm': other.name})
        self.assertEqual(QSO.objects.count(), 2)
        self.client.post(url, {'confirm': self.award.name})
        self.assertEqual(list(QSO.objects.values_list('award_id', flat=True)), [other.pk])
        self.assertEqual(list(QSOUploadBatch.objects.values_list('award_id', flat=True)), [other.pk])
