import logging
import time

from django.core.management.base import BaseCommand
from django.utils import timezone
from django.db import close_old_connections, transaction

from coordination.services import close_expired
from coordination.models import RequestCounter, Award, Reservation, QSO, QSOImportJob, QSOUploadBatch
from coordination.qso_import import process_job


def next_job():
    pending = QSOImportJob.objects.filter(failed=False)
    candidates = Award.objects.filter(pk__in=pending.values('batch__award_id')).only(
        'start_date', 'end_date', 'time_zone', 'review_until')
    writable = [a.pk for a in candidates if not a.log_locked]
    return pending.filter(batch__award_id__in=writable).order_by('pk').values(
        'pk', 'batch_id', 'batch__award_id').first()


class Command(BaseCommand):
    help = 'Procesa importaciones ADIF pendientes.'

    def handle(self, *args, **options):
        sweep = 0
        while True:
            close_old_connections()
            if time.monotonic() >= sweep:
                RequestCounter.objects.filter(expires_at__lte=timezone.now()).delete()
                expired = Reservation.objects.filter(ended_at=None, award__end_date__isnull=False)
                for award in Award.objects.filter(pk__in=expired.values('award_id')):
                    close_expired(award)
                sweep = time.monotonic() + 30
            job = next_job()
            if job is None:
                time.sleep(1)
                continue
            try:
                process_job(job['pk'])
            except Exception:
                logging.exception('Error en la importación ADIF %s', job['pk'])
                with transaction.atomic():
                    if Award.objects.select_for_update().get(pk=job['batch__award_id']).log_locked:
                        continue
                    batch = QSOUploadBatch.objects.select_for_update().filter(pk=job['batch_id']).first()
                    if batch and QSOImportJob.objects.filter(pk=job['pk']).update(failed=True, payload=b''):
                        QSO.objects.filter(award_id=batch.award_id, batch_id=batch.token).delete()
                        batch.inserted = 0
                        batch.save(update_fields=['inserted'])
