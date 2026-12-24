import logging
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections, transaction

from django.db.models import Q
from django.utils import timezone
from coordination.services import close_expired
from coordination.models import Award, Reservation, QSO, QSOImportJob, QSOUploadBatch
from coordination.qso_import import process_job


class Command(BaseCommand):
    help = 'Procesa importaciones ADIF pendientes.'

    def handle(self, *args, **options):
        sweep = 0
        while True:
            close_old_connections()
            now = timezone.now()
            if time.monotonic() >= sweep:
                expired = Reservation.objects.filter(ended_at=None, award__end_date__lt=now.date())
                for award in Award.objects.filter(pk__in=expired.values('award_id')):
                    close_expired(award)
                sweep = time.monotonic() + 30
            writable = (Q(batch__award__end_date__isnull=True) | Q(batch__award__end_date__gte=now.date())
                        | Q(batch__award__review_until__gt=now))
            job = QSOImportJob.objects.filter(writable, failed=False).order_by('pk').values(
                'pk', 'batch_id', 'batch__award_id').first()
            if job is None:
                time.sleep(1)
                continue
            try:
                process_job(job['pk'])
            except Exception:
                logging.exception('Error en la importación ADIF %s', job['pk'])
                with transaction.atomic():
                    if Award.objects.select_for_update().get(pk=job['batch__award_id']).frozen:
                        continue
                    batch = QSOUploadBatch.objects.select_for_update().filter(pk=job['batch_id']).first()
                    if batch and QSOImportJob.objects.filter(pk=job['pk']).update(failed=True, payload=b''):
                        QSO.objects.filter(award_id=batch.award_id, batch_id=batch.token).delete()
                        batch.inserted = 0
                        batch.save(update_fields=['inserted'])
