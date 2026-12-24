import re
from itertools import islice

from django.db import transaction

from .adif import parse
from .models import Award, QSO, QSOImportJob, QSOUploadBatch

ASYNC_THRESHOLD = 256 * 1024
END = re.compile(rb'<eor\s*/?>', re.I)
HEADER = re.compile(rb'<eoh>', re.I)


def insert_records(batch, raw, count):
    rows = [
        QSO(**{**item, 'batch_id': batch.token}, award_id=batch.award_id,
            operator_id=batch.operator_id)
        for item in parse(raw.decode('utf-8', errors='replace'))
    ]
    QSO.objects.bulk_create(rows, batch_size=500, ignore_conflicts=True)
    total = QSO.objects.filter(batch_id=batch.token, award_id=batch.award_id).count()
    batch.duplicates += len(rows) - (total - batch.inserted)
    batch.inserted = total
    batch.parsed += count
    batch.invalid += max(0, count - len(rows))
    batch.save(update_fields=['parsed', 'inserted', 'duplicates', 'invalid'])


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
            start = current.offset
            if start == 0:
                header = HEADER.search(payload)
                start = header.end() if header else 0
            ends = list(islice(END.finditer(payload, start), 500))
            end = ends[-1].end() if len(ends) == 500 else len(payload)
            insert_records(batch, payload[start:end], len(ends))
            if end == len(payload):
                current.delete()
                return
            current.offset = end
            current.save(update_fields=['offset'])
