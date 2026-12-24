from django.views.decorators.debug import sensitive_post_parameters
from django.utils.translation import gettext as tr
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.db import transaction
from django.http import HttpResponse
from django.urls import reverse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from .forms import CallsignAuthenticationForm, ReservationForm, AwardForm, ADIFUploadForm
from .models import Award, AwardImage, Operator, Reservation, QSO, QSOUploadBatch, ChatMessage, BANDS, MODES, BAND_MODES
from .services import can_change_log, require_log_change, close_expired, can_manage, can_release, is_admin, release, release_own, require_access, reserve

class OperatorLoginView(LoginView):
    def get(self, request, *args, **kwargs):
        from django.conf import settings
        if settings.OIDC_ISSUER and 'stopped' not in request.GET:
            return redirect('oidc-start')
        return super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        from django.conf import settings
        if settings.OIDC_ISSUER:
            raise PermissionDenied
        return super().post(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        from django.conf import settings
        return {**super().get_context_data(**kwargs), 'oidc_enabled': bool(settings.OIDC_ISSUER)}

    def form_valid(self, form):
        language = self.request.session.pop('guest_language', None)
        response = super().form_valid(form)
        if language:
            Operator.objects.filter(pk=self.request.user.pk).update(language=language)
        return response

    template_name = "registration/login.html"
    authentication_form = CallsignAuthenticationForm
    redirect_authenticated_user = True

def visible_awards(user, include_closed=False):
    awards = Award.objects.filter(is_active=True)
    if not (user.is_superuser or user.is_coordinator):
        awards = awards.filter(Q(is_restricted=False) | Q(members=user) | Q(managers=user)).distinct()
    if not include_closed:
        candidates = awards.only('start_date', 'end_date', 'time_zone', 'is_active')
        awards = awards.filter(pk__in=[a.pk for a in candidates if a.operating])
    return awards.order_by('name')


@login_required
@never_cache
def dashboard(request):
    awards = visible_awards(request.user)
    first_award = awards.filter(pk=request.session.get('current_award_id')).first() or awards.first()
    if not first_award:
        first_award = visible_awards(request.user, include_closed=True).order_by('-end_date').first()
    if first_award:
        return award_detail(request, first_award.pk)
    return render(request, 'coordination/dashboard.html', {'awards': awards, 'tab': 'activity'})


@login_required
@never_cache
def award_detail(request, pk):
    award = get_object_or_404(Award, pk=pk)
    require_access(request.user, award)
    request.session['current_award_id'] = award.pk
    from .dx_cluster import panel_context
    context = activity_context(request, award)
    context.update(panel_context(request.user, award))
    return render(request, 'coordination/award.html', context)


def activity_context(request, award):
    close_expired(award)
    rows = list(Reservation.objects.filter(award=award, ended_at__isnull=True).select_related('operator'))
    slots = {(row.band, row.mode): row for row in rows}
    operating = award.operating
    matrix = [{'band': band, 'cells': [{'band': band, 'mode': mode, 'enabled': operating and award.allows(band, mode) and mode in BAND_MODES[band],
                'reservation': slots.get((band, mode))} for mode in MODES]} for band in reversed(BANDS)]
    return {'award': award, 'awards': visible_awards(request.user, include_closed=True),
        'reservations': rows, 'matrix': matrix, 'modes': MODES, 'tab': 'activity',
        'operator_count': len({row.operator_id for row in rows}), 'band_count': len({row.band for row in rows}),
        'has_image': AwardImage.objects.filter(award=award).exists(),
        'can_release_others': is_admin(request.user), 'can_manage': can_manage(request.user, award)}


@login_required
@never_cache
def activity_state(request, pk):
    import hashlib
    import json
    from django.http import JsonResponse
    from django.template.loader import render_to_string
    award = get_object_or_404(Award, pk=pk)
    require_access(request.user, award)
    context = activity_context(request, award)
    rows = context['reservations']
    signature = [request.LANGUAGE_CODE, award.name, award.is_active, award.finished, award.scheduled, str(award.start_date), str(award.end_date), award.time_zone, award.allowed_bands, award.allowed_modes, context['can_release_others'],
                 [(row.pk, row.band, row.mode, row.operator_id, row.operator.username) for row in rows]]
    revision = hashlib.sha256(json.dumps(signature).encode()).hexdigest()
    if request.GET.get('revision') == revision:
        return JsonResponse({'revision': revision})
    return JsonResponse({'revision': revision,
        'html': render_to_string('coordination/live_matrix.html', context, request=request)})


@login_required
@never_cache
def statistics(request, pk):
    from .statistics import summarize
    award = get_object_or_404(Award, pk=pk)
    require_access(request.user, award)
    close_expired(award)
    rows = list(Reservation.objects.filter(award=award, ended_at__isnull=False).select_related('operator'))
    section = request.GET.get('section', 'timeline')
    if section not in ('timeline', 'operators', 'bands', 'hours', 'recent'):
        section = 'timeline'
    request.session['current_award_id'] = award.pk
    context = summarize(rows)
    context.update({'award': award, 'awards': visible_awards(request.user, include_closed=True), 'tab': 'stats',
                    'section': section, 'history': rows[:20], 'can_manage': can_manage(request.user, award)})
    return render(request, 'coordination/statistics.html', context)


def scoped_log(request, award):
    from django import forms

    class Filters(forms.Form):
        operator = forms.IntegerField(required=False, min_value=1, max_value=2**63-1)
        date_from = forms.DateField(required=False)
        date_to = forms.DateField(required=False)
        call = forms.CharField(required=False)
        band = forms.CharField(required=False)
        mode = forms.CharField(required=False)

    rows = QSO.objects.filter(award=award)
    if not can_manage(request.user, award):
        rows = rows.filter(operator=request.user)
    filters = Filters(request.GET)
    if not filters.is_valid():
        return rows.none()
    for field, lookup in [('operator', 'operator_id'), ('call', 'call__icontains'),
                          ('date_from', 'qso_date__gte'), ('date_to', 'qso_date__lte'),
                          ('band', 'band'), ('mode', 'mode')]:
        value = filters.cleaned_data[field]
        if value:
            rows = rows.filter(**{lookup: value})
    if award.duplicate_rule != 'none':
        from django.db.models import F, Subquery
        from django.db.models.lookups import In
        rows = rows.annotate(is_duplicate=In(F('pk'), Subquery(
            QSO.activity_duplicates(award).values('pk'))))
        status = request.GET.get('qso_status')
        if status in ('valid', 'duplicate'):
            rows = rows.filter(is_duplicate=status == 'duplicate')
    return rows


@login_required
@never_cache
def qso_log(request, pk):
    award = get_object_or_404(Award, pk=pk)
    require_access(request.user, award)
    from django import forms
    manager = can_manage(request.user, award)
    batches = award.qso_batches.select_related('operator')
    operators = Operator.objects.filter(qsos__award=award).distinct().order_by('username')
    if not manager:
        batches = batches.filter(operator=request.user)
        operators = operators.filter(pk=request.user.pk)
        if request.POST.get('upload_for'):
            raise PermissionDenied

    def upload_form(bound=False):
        form = ADIFUploadForm(request.POST if bound else None, request.FILES if bound else None)
        if manager:
            targets = Operator.objects.filter(is_active=True)
            if award.is_restricted:
                targets = targets.filter(Q(member_awards=award) | Q(managed_awards=award) |
                                         Q(is_superuser=True) | Q(is_coordinator=True)).distinct()
            form.fields['upload_for'] = forms.ModelChoiceField(
                queryset=targets.order_by('username'), required=False, initial=request.user.pk,
                label=tr('Subir en nombre de'), empty_label=tr('Mi cuenta'))
            form.order_fields(['upload_for', 'file'])
        return form

    form = upload_form(request.method == 'POST')
    result = None
    if request.method == 'POST' and form.is_valid():
        import uuid
        from .models import QSOImportJob
        from .qso_import import ASYNC_THRESHOLD, END, insert_records
        upload = form.cleaned_data['file']
        raw = upload.read()
        owner = form.cleaned_data.get('upload_for') or request.user
        with transaction.atomic():
            locked = Award.objects.select_for_update().get(pk=award.pk)
            require_log_change(request.user, locked)
            batch = QSOUploadBatch.objects.create(token=uuid.uuid4(), award=award, operator=owner,
                                                  filename=upload.name[:255])
            if len(raw) >= ASYNC_THRESHOLD:
                QSOImportJob.objects.create(batch=batch, payload=raw, size=len(raw))
                return redirect('qso-log', pk=pk)
            insert_records(batch, raw, sum(1 for _ in END.finditer(raw)))
            result = batch
        form = upload_form()
    section = request.GET.get('section', 'timeline')
    if section not in ('timeline', 'matrix', 'bands', 'hours', 'dxcc', 'map'):
        section = 'timeline'
    from django.core.paginator import Paginator
    qs = scoped_log(request, award).select_related('operator')
    band, mode, operator = request.GET.get('band',''), request.GET.get('mode',''), request.GET.get('operator','')
    date_from, date_to, call = request.GET.get('date_from',''), request.GET.get('date_to',''), request.GET.get('call','')
    page = Paginator(qs, 50).get_page(request.GET.get('page'))
    all_qsos = qs.order_by()
    from django.db.models import Count
    charts = {'bands': list(all_qsos.values('band').annotate(count=Count('id')).order_by('-count')), 'modes': list(all_qsos.values('mode').annotate(count=Count('id')).order_by('-count')), 'operators': list(all_qsos.values('operator__username').annotate(count=Count('id')).order_by('-count')), 'dates': list(all_qsos.values('qso_date').annotate(count=Count('id')).order_by('qso_date'))}
    hour_counts = {hour: count for hour, count in all_qsos.values_list('time_on__hour').annotate(count=Count('id'))}
    max_hour = max(hour_counts.values(), default=1)
    charts['hours'] = [{'hour': hour, 'count': hour_counts.get(hour, 0), 'percent': round(hour_counts.get(hour, 0) * 100 / max_hour, 2)} for hour in range(24)]
    max_band = max((x['count'] for x in charts['bands']), default=1)
    for item in charts['bands']:
        item['percent'] = round(item['count'] * 100 / max_band, 2)
    total = all_qsos.count()
    duplicates = all_qsos.filter(is_duplicate=True).count() if award.duplicate_rule != "none" else 0
    mode_offset = 0
    for item in charts['modes']:
        item['percent'] = round(item['count'] * 100 / total, 2) if total else 0
        item['offset'] = -mode_offset
        mode_offset += item['percent']
    max_date = max((x['count'] for x in charts['dates']), default=1)
    cumulative = 0; timeline_points = []
    for index, item in enumerate(charts['dates']):
        cumulative += item['count']; item['cumulative'] = cumulative
        item['percent'] = round(item['count'] * 100 / max_date, 2)
        x = 50 if len(charts['dates']) == 1 else index * 100 / (len(charts['dates']) - 1)
        y = 100 - (cumulative * 100 / total if total else 0)
        timeline_points.append(f'{x:.2f},{y:.2f}')
    charts['timeline_points'] = ' '.join(timeline_points)
    pair_counts = {(x['band'],x['mode']):x['count'] for x in all_qsos.values('band','mode').annotate(count=Count('id'))}
    matrix_max = max(pair_counts.values(), default=0)
    heat_stops = [(0.0, (49,54,149)), (.25, (69,117,180)), (.5, (116,173,209)), (.7, (254,224,144)), (.85, (253,174,97)), (1.0, (244,109,67))]
    def heat_style(count):
        if not count or not matrix_max: return '', '#fff'
        ratio = count / matrix_max; left, right = heat_stops[0], heat_stops[-1]
        for index in range(1, len(heat_stops)):
            if ratio <= heat_stops[index][0]: left, right = heat_stops[index - 1], heat_stops[index]; break
        position = (ratio - left[0]) / (right[0] - left[0] or 1)
        rgb = tuple(round(left[1][channel] + (right[1][channel] - left[1][channel]) * position) for channel in range(3))
        return '#%02x%02x%02x' % rgb, ('#10131a' if ratio >= .58 else '#fff')
    matrix = []
    log_bands = list(BANDS) + sorted({b for b, _ in pair_counts} - set(BANDS))
    log_modes = list(MODES) + sorted({m for _, m in pair_counts} - set(MODES))
    for band_name in log_bands:
        cells = []
        for mode_name in log_modes:
            count = pair_counts.get((band_name, mode_name), 0); color, text_color = heat_style(count)
            cells.append({'mode': mode_name, 'count': count, 'color': color, 'text_color': text_color})
        if any(cell['count'] for cell in cells): matrix.append({'band': band_name, 'cells': cells})
    from collections import defaultdict, Counter
    from .dxcc import resolve
    from .contact_map import ContactMap
    locations = ContactMap()
    entities = defaultdict(Counter)
    for row in all_qsos.order_by().values('call', 'gridsquare').annotate(total=Count('id')).iterator():
        entity, prefix = resolve(row['call'])
        locations.add(row['gridsquare'], entity, row['total'])
        entities[entity][prefix] += row['total']
    dxcc = []
    for entity, prefixes in entities.items():
        entity_total = sum(prefixes.values())
        dxcc.append({'entity': entity, 'total': entity_total, 'prefixes': [
            {'prefix': prefix, 'count': count, 'percent': round(count * 100 / max(entity_total, 1), 2)}
            for prefix, count in prefixes.most_common()
        ]})
    dxcc.sort(key=lambda row: (-row['total'], row['entity']))
    dxcc_max = max((row['total'] for row in dxcc), default=1)
    for row in dxcc:
        row['percent'] = round(row['total'] * 100 / dxcc_max, 2)
    active_days = len(charts['dates']); busiest = max(charts['dates'], key=lambda x:x['count'], default=None); peak = max(charts['hours'], key=lambda x:x['count'], default=None)
    summary = {'main_band': charts['bands'][0]['band'] if charts['bands'] else '—', 'main_mode': charts['modes'][0]['mode'] if charts['modes'] else '—', 'busiest': busiest, 'average': round(total / active_days, 1) if active_days else 0, 'peak': peak, 'active_days': active_days}
    chart_data = {'dates': [{'date': item['qso_date'], 'count': item['count'], 'cumulative': item['cumulative']} for item in charts['dates']], 'bands': charts['bands'], 'modes': charts['modes'], 'hours': charts['hours'], 'matrix': matrix, 'dxcc': dxcc, 'map': locations.data()}
    return render(request, 'coordination/qso_log.html', {'award': award, 'awards': visible_awards(request.user, include_closed=True), 'tab': 'qso', 'section': section, 'form': form, 'qsos': page, 'page': page, 'result': result, 'qso_count': total, "valid_count": total - duplicates, "duplicate_count": duplicates, 'unique_count': all_qsos.values('call').distinct().count(), 'summary': summary, 'dxcc': dxcc, 'qso_chart_data': chart_data, 'bands': BANDS, 'modes': MODES, 'operators': operators, 'selected_band': band, 'selected_mode': mode, 'selected_operator': operator, 'date_from': date_from, 'date_to': date_to, 'call': call, 'charts': charts, 'matrix': matrix, 'matrix_max': matrix_max, 'pending_batches': batches.filter(job__isnull=False).select_related('job').defer('job__payload'), 'batches': batches[:20], 'editable_log': can_change_log(request.user, award), 'can_manage': can_manage(request.user, award)})


@login_required
def qso_export(request, pk):
    award = get_object_or_404(Award, pk=pk); require_access(request.user, award)
    from django.http import HttpResponse
    from .adif import export
    response = HttpResponse(export(scoped_log(request, award).select_related('operator', 'award')), content_type='application/adif')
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
    if batch.operator_id != request.user.pk and not can_manage(request.user, award): raise PermissionDenied
    removed = QSO.objects.filter(award=award, batch_id=token).delete()[0]; batch.delete()
    messages.success(request, f'Importación deshecha: {removed} QSOs eliminados.')
    return redirect('qso-log', pk=pk)

@login_required
@never_cache
def qso_progress(request, pk, token):
    from django.http import JsonResponse
    from .models import QSOImportJob
    award = get_object_or_404(Award, pk=pk)
    require_access(request.user, award)
    batch = get_object_or_404(QSOUploadBatch, award=award, token=token)
    if batch.operator_id != request.user.pk and not can_manage(request.user, award):
        raise PermissionDenied
    job = QSOImportJob.objects.defer('payload').filter(batch=batch).first()
    return JsonResponse({'done': job is None, 'failed': bool(job and job.failed),
                         'percent': job.offset * 100 // job.size if job else 100,
                         'inserted': batch.inserted, 'duplicates': batch.duplicates, 'invalid': batch.invalid})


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


@login_required
@never_cache
@transaction.atomic
def manage_awards(request, pk=None):
    if request.method == 'POST':
        request.user = Operator.objects.select_for_update().get(pk=request.user.pk)
    global_admin = is_admin(request.user)
    awards_query = Award.objects.select_for_update() if request.method == 'POST' else Award.objects.all()
    if pk:
        award = get_object_or_404(awards_query, pk=pk)
    else:
        selected = None if request.GET.get('new') == '1' else request.session.get('current_award_id')
        award = get_object_or_404(awards_query, pk=selected) if selected else None
    if not global_admin and (pk is None or award is None or not can_manage(request.user, award)):
        raise PermissionDenied
    if award and award.frozen and request.method == 'POST':
        raise PermissionDenied
    form = AwardForm(request.POST if request.method == 'POST' else None, request.FILES or None, instance=award)
    if award and award.finished:
        for key in ('name', 'start_date', 'end_date', 'time_zone'):
            form.fields[key].disabled = True
    if not global_admin:
        # Only global coordinators can appoint managers, including themselves.
        form.fields.pop('managers')
    if request.method == 'POST' and form.is_valid():
        award = form.save()
        messages.success(request, 'Indicativo especial guardado.')
        return redirect('manage-award', pk=award.pk)
    awards = Award.objects.all() if global_admin else request.user.managed_awards.all()
    slot_selection = (form.data.getlist('allowed_slots') if form.is_bound else ([f'{b}|{m}' for b, m in award.allowed_slots] if award and award.allowed_slots else []))
    permission_rows = [{'band': band, 'cells': [{'mode': mode, 'compatible': mode in BAND_MODES[band], 'value': f'{band}|{mode}'} for mode in MODES]} for band in BANDS]
    return render(request, 'coordination/manage.html', {'award': award, 'awards': awards.order_by('name'),
        'form': form, 'tab': 'manage', 'global_admin': global_admin, 'can_manage': bool(award), 'has_image': form.has_image,
        'bands': BANDS, 'modes': MODES, 'permission_rows': permission_rows,
        'slot_selection': slot_selection})


@login_required
@never_cache
def award_image(request, pk):
    award = get_object_or_404(Award, pk=pk)
    require_access(request.user, award)
    picture = get_object_or_404(AwardImage, award=award)
    response = HttpResponse(bytes(picture.data), content_type=picture.content_type)
    response['X-Content-Type-Options'] = 'nosniff'
    return response


@login_required
@require_POST
def reserve_view(request, pk):
    award = get_object_or_404(Award, pk=pk)
    require_access(request.user, award)
    form = ReservationForm(request.POST, award=award)
    if form.is_valid():
        if request.POST.get('confirmed') != '1':
            return render(request, 'coordination/confirm.html', {
                'award': award, 'tab': 'activity', 'title': tr('Confirmar reserva'),
                'prompt': tr("¿Reservar %(band)s · %(mode)s en %(award)s? Si ya tienes una reserva en este indicativo, se liberará automáticamente.") % {**form.cleaned_data, "award": award.name},
                'fields': form.cleaned_data, 'cancel_url': reverse('award', args=[pk])})
        try:
            reserve(request.user, pk, **form.cleaned_data)
            messages.success(request, tr("Reserva confirmada."))
        except ValidationError as exc:
            messages.error(request, " ".join(tr(message) for message in exc.messages))
    else:
        messages.error(request, tr("Selecciona una banda y un modo válidos."))
    return redirect("award", pk=pk)

@login_required
@require_POST
def release_view(request, pk):
    row = get_object_or_404(Reservation, pk=pk)
    if not can_release(request.user, row):
        raise PermissionDenied
    if request.POST.get('confirmed') != '1':
        return render(request, 'coordination/confirm.html', {
            'award': row.award, 'tab': 'activity', 'title': tr('Confirmar desbloqueo'),
            'prompt': tr("¿Liberar %(band)s · %(mode)s de %(operator)s en %(award)s?") % {"band": row.band, "mode": row.mode, "operator": row.operator.username, "award": row.award.name},
            'cancel_url': reverse('award', args=[row.award_id])})
    release(request.user, pk)
    messages.success(request, tr("Reserva liberada."))
    return redirect("award", pk=row.award_id)

@login_required
@require_POST
def logout_view(request):
    release_own(request.user)
    logout(request)
    from django.conf import settings
    if settings.OIDC_ISSUER:
        messages.info(request, tr("Sesión cerrada en QuendAward. La sesión de Authentik puede seguir activa."))
        return redirect(reverse('login') + '?stopped=1')
    return redirect("login")


@login_required
@never_cache
@sensitive_post_parameters()
def settings_view(request):
    from django.contrib.auth.forms import PasswordChangeForm
    from django.contrib.auth import update_session_auth_hash
    from django.conf import settings
    from .passwords import DirectoryPasswordForm
    data = request.POST if request.method == 'POST' else None
    form = None
    if settings.LDAP_ISSUER:
        if request.user.authentik_managed and not request.user.is_staff and not request.user.is_superuser:
            form = DirectoryPasswordForm(request.user, data)
    elif not settings.OIDC_ISSUER:
        form = PasswordChangeForm(request.user, data)
    if data is not None:
        if form is None:
            raise PermissionDenied
        if form.is_valid():
            try:
                user = form.save()
            except ValidationError as error:
                form.add_error(None, error)
            else:
                update_session_auth_hash(request, user)
                messages.success(request, tr('Contraseña actualizada.'))
                return redirect('settings')
    from .models import TelegramAccount
    return render(request, 'coordination/settings.html', {
        'tab': 'settings', 'form': form, 'directory': bool(settings.LDAP_ISSUER), 'telegram_enabled': bool(settings.TELEGRAM_BOT_TOKEN),
        'telegram': TelegramAccount.objects.filter(operator=request.user).first(),
        'telegram_awards': visible_awards(request.user),
    })


@login_required
@require_POST
@transaction.atomic
def award_review(request, pk):
    from datetime import timedelta
    from django.utils import timezone
    award = get_object_or_404(Award.objects.select_for_update(), pk=pk)
    action = request.POST.get('review')
    if not is_admin(request.user) or not award.finished or action not in ('open', 'close'):
        raise PermissionDenied
    award.review_until = timezone.now() + timedelta(hours=24) if action == 'open' else None
    award.save(update_fields=['review_until'])
    return redirect('manage-award', pk=pk)
