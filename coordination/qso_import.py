"""Django persistence and worker transactions for ADIF imports."""

from django.db import transaction

from .logbook.importing import BLOCK_SIZE, import_block
from .models import Award, QSO, QSOImportJob, QSOUploadBatch

ASYNC_THRESHOLD = 256 * 1024


def insert_records(batch, payload, offset=0, *, limit=None):
    """Use the unique database constraint for conflicts within and across batches."""

    def store(records):
        rows = [
            QSO(
                **item, batch_id=batch.token, award_id=batch.award_id, operator_id=batch.operator_id
            )
            for item in records
        ]
        QSO.objects.bulk_create(rows, batch_size=BLOCK_SIZE, ignore_conflicts=True)
        total = QSO.objects.filter(batch_id=batch.token, award_id=batch.award_id).count()
        return total - batch.inserted

    progress = import_block(payload, offset, store, limit=limit)
    batch.duplicates += progress.duplicates
    batch.inserted += progress.inserted
    batch.parsed += progress.parsed
    batch.invalid += progress.invalid
    batch.save(update_fields=['parsed', 'inserted', 'duplicates', 'invalid'])
    return progress.offset


def process_job(job_id):
    job = QSOImportJob.objects.filter(pk=job_id, failed=False).first()
    if job is None:
        return
    award_id = job.batch.award_id
    payload = bytes(job.payload)
    while True:
        with transaction.atomic():
            if Award.objects.select_for_update().get(pk=award_id).log_locked:
                return
            batch = QSOUploadBatch.objects.select_for_update().filter(pk=job.batch_id).first()
            current = QSOImportJob.objects.defer('payload').filter(pk=job_id, failed=False).first()
            if batch is None or current is None:
                return
            end = insert_records(batch, payload, current.offset, limit=BLOCK_SIZE)
            if end == len(payload):
                current.delete()
                return
            current.offset = end
            current.save(update_fields=['offset'])
