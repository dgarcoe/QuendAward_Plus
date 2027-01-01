from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Max
from django.urls import reverse
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from ..adif import export
from ..award_access import can_manage, require_access, visible_awards
from ..models import BANDS, MODES, QSO, Award, Operator, QSOImportJob, QSOUploadBatch, Reservation
from ..qso_filters import scoped_log
from ..qso_statistics import log_statistics
from ..qso_upload import submit_upload, upload_form
from ..statistics import summarize
from ..services import can_change_log, require_log_change


def _return_to_log(request, pk):
    if request.GET.get('from') == 'manage':
        return redirect(reverse('qso-log', args=[pk]) + '?from=manage&view=manage')
    return redirect('qso-log', pk=pk)


@login_required
@never_cache
def qso_log(request, pk):
    award = get_object_or_404(Award, pk=pk)
    require_access(request.user, award)
    if request.method == 'GET' and request.GET.get('log_revision') == '1':
        return JsonResponse(award.qsos.aggregate(count=Count('pk'), latest=Max('pk')))
    if request.session.get('current_award_id') != award.pk:
        request.session['current_award_id'] = award.pk
    manager = can_manage(request.user, award)
    batches = award.qso_batches.select_related('operator')
    operators = Operator.objects.filter(qsos__award=award).distinct().order_by('username')
    if not manager:
        batches = batches.filter(operator=request.user)
        if request.POST.get('upload_for'):
            raise PermissionDenied

    editable = can_change_log(request.user, award)
    if request.method == 'POST' and not editable:
        raise PermissionDenied
    log_view = request.GET.get('view', 'stats' if 'section' in request.GET else 'contacts')
    if log_view not in ('contacts', 'stats', 'manage'):
        log_view = 'contacts'
    if request.method == 'POST':
        log_view = 'manage'
    form = (
        upload_form(request, award, manager, bound=request.method == 'POST')
        if editable and log_view == 'manage'
        else None
    )
    result = None
    if request.method == 'POST' and form is not None and form.is_valid():
        result = submit_upload(request, award, form)
        if result is None:
            return _return_to_log(request, pk)
        form = upload_form(request, award, manager)
    section = request.GET.get('section', 'timeline')
    if section not in ('timeline', 'matrix', 'bands', 'hours', 'dxcc', 'map'):
        section = 'timeline'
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
    export_count = 0
    page = None
    batch_page = None
    if log_view == 'manage':
        batch_page = Paginator(batches, 20).get_page(request.GET.get('batch_page'))
    filtered = any((call, band, mode, operator, date_from, date_to, request.GET.get('qso_status')))
    stats = {}
    if log_view != 'manage':
        qs = scoped_log(request.user, award, request.GET)
        columns = {'date': ('qso_date', 'time_on'), 'call': ('call',), 'band': ('band',),
                   'mode': ('mode',), 'frequency': ('frequency',), 'operator': ('operator__username',),
                   'origin': ('origin',)}
        sort = request.GET.get('sort', '-date') if log_view == 'contacts' else '-date'
        if sort.removeprefix('-') not in columns:
            sort = '-date'
        sign = '-' if sort.startswith('-') else ''
        ordering = [sign + field for field in columns[sort.removeprefix('-')]] + [sign + 'pk']
        revision = award.qsos.aggregate(count=Count('pk'), latest=Max('pk')) if log_view == 'contacts' else {}
        index, stats = log_statistics(qs, ordering)
        stats.update(sort=sort, log_revision=revision)
        if log_view == 'stats' and index and not filtered:
            rows = Reservation.objects.filter(award=award, ended_at__isnull=False)
            rows = rows.select_related('operator').only(
                'operator__username', 'started_at', 'ended_at', 'band', 'mode'
            ).order_by()
            stats['activity_totals'] = summarize(list(rows))
        if log_view == 'contacts':
            export_count = (
                len(index)
                if manager
                else next(
                    (
                        item['count']
                        for item in stats['charts']['operators']
                        if item['operator__username'] == request.user.username
                    ),
                    0,
                )
            )
            page = Paginator(index, 50).get_page(request.GET.get('page'))
            # Preserve the duplicate flags calculated across the full award.
            flags = dict(page.object_list)
            contacts = list(award.qsos.filter(pk__in=flags).select_related('operator'))
            for contact in contacts:
                contact.is_duplicate = flags[contact.pk]
            by_id = {row.pk: row for row in contacts}
            page.object_list = [by_id[pk] for pk in flags if pk in by_id]
    return render(
        request,
        'coordination/qso_log.html',
        {
            **stats,
            'award': award,
            'awards': visible_awards(request.user, include_closed=True),
            'tab': 'stats' if log_view == 'stats' else 'qso',
            'in_management': manager and request.GET.get('from') == 'manage',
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
            'batches': batch_page,
            'editable_log': editable,
            'export_count': export_count,
            'log_view': log_view,
            'filtered': filtered,
            'can_manage': manager,
        },
    )


@login_required
def qso_export(request, pk):
    award = get_object_or_404(Award, pk=pk)
    response = HttpResponse(
        export(
            scoped_log(request.user, award, request.GET, for_export=True).select_related(
                'operator', 'award'
            )
        ),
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
    return _return_to_log(request, pk)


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
        return _return_to_log(request, pk)
    list(award.qso_batches.select_for_update().order_by('pk').values_list('pk', flat=True))
    removed = QSO.objects.filter(award=award).delete()[0]
    award.qso_batches.all().delete()
    messages.success(request, f'Libro de {award.name} vaciado. QSOs eliminados: {removed}.')
    return _return_to_log(request, pk)
