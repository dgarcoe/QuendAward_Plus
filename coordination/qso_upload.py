"""Validate the upload owner and submit an ADIF batch."""

import uuid
from django import forms
from django.db import transaction
from django.utils.translation import gettext as tr

from .award_access import eligible_operators
from .forms import ADIFUploadForm
from .models import Award, QSOImportJob, QSOUploadBatch
from .qso_import import ASYNC_THRESHOLD, END, insert_records
from .services import require_log_change


def upload_form(request, award, manager, bound=False):
    form = ADIFUploadForm(request.POST if bound else None, request.FILES if bound else None)
    if manager:
        targets = eligible_operators(award)
        form.fields['upload_for'] = forms.ModelChoiceField(
            queryset=targets.order_by('username'),
            required=False,
            initial=request.user.pk,
            label=tr('Subir en nombre de'),
            empty_label=tr('Mi cuenta'),
        )
        form.order_fields(['upload_for', 'file'])
    return form


def submit_upload(request, award, form):
    """Return the completed batch, or None when queued for the worker."""
    upload = form.cleaned_data['file']
    raw = upload.read()
    owner = form.cleaned_data.get('upload_for') or request.user
    with transaction.atomic():
        locked = Award.objects.select_for_update().get(pk=award.pk)
        require_log_change(request.user, locked)
        batch = QSOUploadBatch.objects.create(
            token=uuid.uuid4(), award=award, operator=owner, filename=upload.name[:255]
        )
        if len(raw) >= ASYNC_THRESHOLD:
            QSOImportJob.objects.create(batch=batch, payload=raw, size=len(raw))
            return None
        insert_records(batch, raw, sum(1 for _ in END.finditer(raw)))
        return batch
