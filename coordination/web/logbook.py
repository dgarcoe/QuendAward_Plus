from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from ..adif import export
from ..award_access import can_manage, require_access, visible_awards
from ..models import BANDS, MODES, QSO, Award, Operator, QSOImportJob, QSOUploadBatch
from ..qso_filters import scoped_log
from ..qso_statistics import log_statistics
from ..qso_upload import submit_upload, upload_form
from ..services import can_change_log, require_log_change


@login_required
@never_cache
def qso_log(request, pk):
    award = get_object_or_404(Award, pk=pk)
    require_access(request.user, award)
    if request.session.get('current_award_id') != award.pk:
        request.session['current_award_id'] = award.pk
    manager = can_manage(request.user, award)
    batches = award.qso_batches.select_related('operator')
    operators = Operator.objects.filter(qsos__award=award).distinct().order_by('username')
    if not manager:
        batches = batches.filter(operator=request.user)
        operators = operators.filter(pk=request.user.pk)
        if request.POST.get('upload_for'):
            raise PermissionDenied

    form = upload_form(request, award, manager, bound=request.method == 'POST')
    result = None
    if request.method == 'POST' and form.is_valid():
        result = submit_upload(request, award, form)
        if result is None:
            return redirect('qso-log', pk=pk)
        form = upload_form(request, award, manager)
    section = request.GET.get('section', 'timeline')
    if section not in ('timeline', 'matrix', 'bands', 'hours', 'dxcc', 'map'):
        section = 'timeline'
    qs = scoped_log(request.user, award, request.GET)
    band, mode, operator = (
        request.GET.get('band', ''),
        request.GET.get('mode', ''),
        request.GET.get('operator', ''),
    )
    date_from, date_to, call = (
        request.GET.get('date_from', ''),
        request.GET.get('date_to', ''),
        request.GET.get('call', ''),
    )
    index, stats = log_statistics(qs)
    page = Paginator(index, 50).get_page(request.GET.get('page'))
    # Hydrate only the visible page. Reuse the flags already calculated across
    # the whole award, including contacts hidden by operator and date filters.
    flags = dict(page.object_list)
    visible = award.qsos.filter(pk__in=flags)
    if not manager:
        visible = visible.filter(operator=request.user)
    contacts = list(visible.select_related('operator'))
    for contact in contacts:
        contact.is_duplicate = flags[contact.pk]
    page.object_list = contacts
    return render(
        request,
        'coordination/qso_log.html',
        {
            **stats,
            'award': award,
            'awards': visible_awards(request.user, include_closed=True),
            'tab': 'qso',
            'section': section,
            'form': form,
            'qsos': page,
            'page': page,
            'result': result,
            'bands': BANDS,
            'modes': MODES,
            'operators': operators,
            'selected_band': band,
            'selected_mode': mode,
            'selected_operator': operator,
            'date_from': date_from,
            'date_to': date_to,
            'call': call,
            'pending_batches': batches.filter(job__isnull=False)
            .select_related('job')
            .defer('job__payload'),
            'batches': batches[:20],
            'editable_log': can_change_log(request.user, award),
            'can_manage': manager,
        },
    )


@login_required
def qso_export(request, pk):
    award = get_object_or_404(Award, pk=pk)
    require_access(request.user, award)
    response = HttpResponse(
        export(scoped_log(request.user, award, request.GET).select_related('operator', 'award')),
        content_type='application/adif',
    )
    response['Content-Disposition'] = f'attachment; filename="{award.name}-qsos.adif"'
    return response


@login_required
@require_POST
@transaction.atomic
def qso_batch_delete(request, pk, token):
    award = get_object_or_404(Award.objects.select_for_update(), pk=pk)
    require_access(request.user, award)
    require_log_change(request.user, award)
    batch = get_object_or_404(QSOUploadBatch.objects.select_for_update(), award=award, token=token)
    if batch.operator_id != request.user.pk and not can_manage(request.user, award):
        raise PermissionDenied
    removed = QSO.objects.filter(award=award, batch_id=token).delete()[0]
    batch.delete()
    messages.success(request, f'Importación deshecha: {removed} QSOs eliminados.')
    return redirect('qso-log', pk=pk)


@login_required
@never_cache
def qso_progress(request, pk, token):
    award = get_object_or_404(Award, pk=pk)
    require_access(request.user, award)
    batch = get_object_or_404(QSOUploadBatch, award=award, token=token)
    if batch.operator_id != request.user.pk and not can_manage(request.user, award):
        raise PermissionDenied
    job = QSOImportJob.objects.defer('payload').filter(batch=batch).first()
    return JsonResponse(
        {
            'done': job is None,
            'failed': bool(job and job.failed),
            'percent': job.offset * 100 // job.size if job else 100,
            'inserted': batch.inserted,
            'duplicates': batch.duplicates,
            'invalid': batch.invalid,
        }
    )


@login_required
@require_POST
@transaction.atomic
def qso_clear(request, pk):
    award = get_object_or_404(Award.objects.select_for_update(), pk=pk)
    require_access(request.user, award)
    if not can_manage(request.user, award):
        raise PermissionDenied
    require_log_change(request.user, award)
    if request.POST.get('confirm', '').strip().upper() != award.name.upper():
        messages.error(request, 'Escribe el indicativo especial para confirmar el borrado.')
        return redirect('qso-log', pk=pk)
    list(award.qso_batches.select_for_update().order_by('pk').values_list('pk', flat=True))
    removed = QSO.objects.filter(award=award).delete()[0]
    award.qso_batches.all().delete()
    messages.success(request, f'Libro de {award.name} vaciado. QSOs eliminados: {removed}.')
    return redirect('qso-log', pk=pk)
