import logging
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections, transaction

from coordination.models import QSO, QSOImportJob, QSOUploadBatch
from coordination.qso_import import process_job


class Command(BaseCommand):
    help = 'Procesa importaciones ADIF pendientes.'

    def handle(self, *args, **options):
        while True:
            close_old_connections()
            job = QSOImportJob.objects.filter(failed=False).order_by('pk').values('pk', 'batch_id').first()
            if job is None:
                time.sleep(1)
                continue
            try:
                process_job(job['pk'])
            except Exception:
                logging.exception('Error en la importación ADIF %s', job['pk'])
                with transaction.atomic():
                    batch = QSOUploadBatch.objects.select_for_update().filter(pk=job['batch_id']).first()
                    if batch and QSOImportJob.objects.filter(pk=job['pk']).update(failed=True, payload=b''):
                        QSO.objects.filter(award_id=batch.award_id, batch_id=batch.token).delete()
                        batch.inserted = 0
                        batch.save(update_fields=['inserted'])
