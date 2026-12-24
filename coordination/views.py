from django.views.decorators.debug import sensitive_post_parameters
from django.utils.translation import gettext as tr
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.core.exceptions import PermissionDenied, ValidationError
from .award_access import visible_awards
from .qso_filters import scoped_log
from .qso_statistics import log_statistics
from .qso_upload import submit_upload, upload_form
from django.db import transaction
from django.http import HttpResponse
from django.urls import reverse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from .forms import CallsignAuthenticationForm, ReservationForm, AwardForm
from .models import Award, AwardImage, Operator, Reservation, QSO, QSOUploadBatch, BANDS, MODES, BAND_MODES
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
    plan = award.band_plan()
    matrix = [{'band': band, 'cells': [{'band': band, 'mode': mode, 'enabled': operating and mode in plan[band],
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
    signature = [request.LANGUAGE_CODE, award.name, award.is_active, award.finished, award.scheduled, str(award.start_date), str(award.end_date), award.time_zone, award.allowed_bands, award.allowed_modes, award.allowed_slots, context['can_release_others'],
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


@login_required
@never_cache
def qso_log(request, pk):
    award = get_object_or_404(Award, pk=pk)
    require_access(request.user, award)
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
    from django.core.paginator import Paginator
    qs = scoped_log(request.user, award, request.GET).select_related('operator')
    band, mode, operator = request.GET.get('band',''), request.GET.get('mode',''), request.GET.get('operator','')
    date_from, date_to, call = request.GET.get('date_from',''), request.GET.get('date_to',''), request.GET.get('call','')
    page = Paginator(qs, 50).get_page(request.GET.get('page'))
    return render(request, 'coordination/qso_log.html', {
        **log_statistics(qs),
        'award': award, 'awards': visible_awards(request.user, include_closed=True),
        'tab': 'qso', 'section': section, 'form': form, 'qsos': page, 'page': page,
        'result': result, 'bands': BANDS, 'modes': MODES, 'operators': operators,
        'selected_band': band, 'selected_mode': mode, 'selected_operator': operator,
        'date_from': date_from, 'date_to': date_to, 'call': call,
        'pending_batches': batches.filter(job__isnull=False).select_related('job').defer('job__payload'),
        'batches': batches[:20], 'editable_log': can_change_log(request.user, award),
        'can_manage': manager,
    })


@login_required
def qso_export(request, pk):
    award = get_object_or_404(Award, pk=pk); require_access(request.user, award)
    from django.http import HttpResponse
    from .adif import export
    response = HttpResponse(export(scoped_log(request.user, award, request.GET).select_related('operator', 'award')), content_type='application/adif')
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
