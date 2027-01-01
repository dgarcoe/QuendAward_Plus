"""Public progress and numbered certificates for a special callsign."""
import base64
from io import BytesIO

from PIL import Image, ImageOps
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.core.paginator import Paginator
from django.db.models import Count, F, Sum, Value, Window
from django.db.models.functions import Concat, Rank
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _, gettext_lazy
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_GET

from .activity_policy import closing_time
from .documents.gallery import sample as gallery_sample, thumbnail
from .documents.application import participant_summary
from .documents.django_adapter import discarded_pairs
from .design_layers import overlay_preview, read_layers
from .editor_images import image_url, lightweight, sample_layers
from .award_media import MAX_IMAGE_BYTES, validate_image
from .models import Award, Diploma, DiplomaIssue
from .render_queue import render_slot
from .request_limits import retry_response
from .public_lookup import public_path, Lookup, diploma_path, callsign_award_id, session_delay
from .documents.application import diploma_progress, issue_diploma
from .documents.django_adapter import has_contact, public_card, published_categories, record_diploma, reserve_issue
from .diploma_render import render_pdf
from .qsl_layout import data_uri
from .artwork_layout import draft_artwork
from .diploma_layout import SIZE, Layout, defaults, layers
from .diploma_settings import SettingsForm
from .diploma_scoring import mode_breakdown, shared, system, target_field
from .diploma_rules import Advanced, award_leaderboard, contacts, counts, describe, evaluate, leaderboard, matrix, system_for
from .diploma_validation import MINIMA, SCORING, single_contact_points, validate_repetitions
from .services import can_manage, is_admin


def system_data(data):
    """Ignore stale or forged hidden controls, including when JavaScript is off."""
    mode = data.get('system')
    if mode not in ('qso', 'points'):
        return data
    data = data.copy()
    for key in MINIMA:
        if mode == 'points' or key != 'minimum':
            data[key] = '1'
    for key in list(data):
        if key.startswith('need_') or key in ('area', 'valid_from', 'valid_to', 'special_day', 'extra'):
            del data[key]
        elif mode == 'qso' and (key.startswith('plus_') or key in ('per_band', 'per_mode', 'ranking')):
            del data[key]
    if mode == 'qso':
        for key in SCORING:
            data[key] = '1' if key == 'per_qso' else '0'
    return data


class DiplomaForm(forms.ModelForm):
    system = forms.ChoiceField(label=gettext_lazy('Sistema de concesión'), choices=[
        ('qso', gettext_lazy('Por número de QSOs')),
        ('points', gettext_lazy('Por puntos')),
        ('custom', gettext_lazy('Requisitos personalizados')),
    ])
    image = forms.FileField(required=False, label=gettext_lazy('Fondo del diploma'))
    reset = forms.BooleanField(required=False, label=gettext_lazy('Recuperar el fondo predeterminado'))

    class Meta:
        model = Diploma
        fields = ['name', *MINIMA, *SCORING, 'ranking', 'image', 'reset', 'enabled']
        widgets = {key: forms.NumberInput(attrs={'min': 1}) for key in MINIMA}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial['system'] = system_for(self.instance)
        self.thresholds = [self[key] for key in MINIMA[1:]]
        self.scoring = [self[key] for key in SCORING]
        if self.instance.pk and self.instance.issues.exists():
            self.fields['name'].disabled = True
            self.fields['name'].help_text = _('El nombre se conserva porque ya hay diplomas emitidos.')

    def clean_name(self):
        name = self.cleaned_data['name']
        if self.instance.award.diplomas.exclude(pk=self.instance.pk).filter(name__iexact=name).exists():
            raise forms.ValidationError(_('Ya existe esa categoría.'))
        return name

    def clean(self):
        data = super().clean()
        for key in MINIMA:
            if data.get(key) == 0:
                self.add_error(key, _('El mínimo es 1.'))
        if data.get('system') == 'points' and data.get('points') == 0:
            self.add_error('points', _('El mínimo es 1.'))
        rules = self.instance.rules
        rates = self.instance.award.diploma_rates
        weights = single_contact_points(data, rules, rates)
        if not weights and (data.get('points') or data.get('ranking')):
            self.add_error('per_qso', _('Asigna puntos al menos a un criterio.'))
        validate_repetitions(self.instance.award.duplicate_rule, data, rules, rates)
        if data.get('reset') and data.get('image'):
            self.add_error('image', _('Elige una imagen o recupera el fondo predeterminado.'))
        elif data.get('reset'):
            self.instance.artwork = b''
        elif data.get('image'):
            raw = data['image'].read(MAX_IMAGE_BYTES + 1)
            validate_image(raw)
            with Image.open(BytesIO(raw)) as src:
                image = ImageOps.exif_transpose(src).convert('RGB')
                image.thumbnail(SIZE, Image.Resampling.LANCZOS)
                out = BytesIO()
                image.save(out, 'JPEG', quality=95)
                self.instance.artwork = out.getvalue()
        return data


class PublicLookup(Lookup):
    person = forms.CharField(max_length=80, required=False, label=gettext_lazy('Nombre para el PDF (opcional)'))

    def clean_person(self):
        return ' '.join(self.cleaned_data['person'].split())


def ranked_rows(category):
    if set(category.rules) - {'system'}:
        return leaderboard(category)
    rows = contacts(category.award).order_by().values('call').annotate(
        minimum=Count('pk'), days=Count('qso_date', distinct=True),
        pairs=Count(Concat('band', Value(':'), 'mode'), distinct=True))
    points = F('minimum') * category.per_qso + F('days') * category.per_day + F('pairs') * category.per_pair
    return rows.annotate(points=points).annotate(
        position=Window(expression=Rank(), order_by=F('points').desc())).order_by('-points', 'call')


@never_cache
@require_GET
def ranking(request, category_id):
    category = get_object_or_404(Diploma.objects.select_related('award').defer('artwork', 'layout'),
                                 pk=category_id, enabled=True, ranking=True)
    describe(category)
    if category.award.scheduled:
        raise Http404
    rows = ranked_rows(category)
    return render(request, 'coordination/diploma_ranking.html', dict(
        category=category, award=category.award, link=diploma_path(category.award),
        page=Paginator(rows, 50).get_page(request.GET.get('page'))))


def standings_path(award):
    if not award.public_standings or award.scheduled:
        return ''
    if callsign_award_id(award.name) == award.pk:
        return reverse('award-standings', args=[award.name.upper()])
    return reverse('award-standings-id', args=[award.pk])


@never_cache
@require_GET
def standings(request, callsign=None, pk=None):
    award = get_object_or_404(Award, pk=callsign_award_id(callsign) if callsign else pk,
                              public_standings=True)
    categories = published_categories(award)
    if award.scheduled or not categories:
        raise Http404
    board = award_leaderboard(award, categories)
    return render(request, 'coordination/diploma_ranking.html', dict(
        award=award, link=diploma_path(award), general=True,
        page=Paginator(board, 50).get_page(request.GET.get('page'))))


def certificate(request, category, issue, person=''):
    url = request.build_absolute_uri(reverse('diploma-verify', args=[issue.token])) if issue.pk else None
    return HttpResponse(render_pdf(category, issue, person, url), content_type='application/pdf')


@login_required
@never_cache
@require_http_methods(['GET', 'POST'])
def manage(request, pk, category_id=None):
    if request.POST.get('action') in ('settings', 'save', 'standings'):
        with transaction.atomic():
            award = get_object_or_404(Award.objects.select_for_update(), pk=pk)
            return edit_category(request, award, category_id)
    return edit_category(request, get_object_or_404(Award, pk=pk), category_id)


def category_list(request, award):
    pk = award.pk
    action = request.POST.get('action')
    categories = award.diplomas.defer('artwork', 'layout').annotate(
        issued=Count('issues'), downloads=Sum('issues__downloads', default=0)
    ).order_by('minimum', 'points', 'name')
    settings_form = None
    if action == 'settings':
        settings_form = SettingsForm(request.POST, award, categories)
        if settings_form.is_valid():
            settings_form.save()
            messages.success(request, _('Reglas guardadas.'))
            return redirect('diploma-manage', pk=pk)
    for item in categories:
        describe(item)
    if settings_form is None:
        settings_form = SettingsForm(None, award, categories)
    link = request.build_absolute_uri(diploma_path(award)) if any(c.enabled for c in categories) else ''
    return render(request, 'coordination/diploma_manage.html', dict(
        award=award, categories=categories, link=link, settings_form=settings_form,
        standings_url=standings_path(award) if link else '',
        method=system(award), tab='manage'))


def edit_category(request, award, category_id):
    pk = award.pk
    if request.method == 'POST' and award.frozen:
        raise PermissionDenied
    if not can_manage(request.user, award):
        raise PermissionDenied
    action = request.POST.get('action')
    if action == 'standings':
        award.public_standings = request.POST.get('public_standings') == 'on'
        award.save(update_fields=['public_standings'])
        return redirect('diploma-manage', pk=pk)
    duplicate = request.GET.get('duplicate')
    if award.frozen or action == 'settings' or (
        request.method == 'GET' and not category_id and not duplicate and request.GET.get('new') != '1'
    ):
        return category_list(request, award)
    if request.POST.get('action') == 'overlay':
        return overlay_preview(request, award, diploma=True)
    designs = award.diplomas.all()
    if request.method == 'GET' or request.POST.get('action') == 'layers':
        designs = lightweight(designs, 'artwork')
    category = (get_object_or_404(designs, pk=category_id)
                if category_id else Diploma(award=award))
    original = None
    if duplicate:
        if category_id or not duplicate.isascii() or not duplicate.isdigit() or len(duplicate) > 18:
            raise Http404
        original = get_object_or_404(designs, pk=duplicate)
        # Start from a fresh private instance. Never copy identity, publication or issues.
        for attr in (*MINIMA, *SCORING, 'rules', 'layout', 'ranking'):
            setattr(category, attr, getattr(original, attr))
        if request.method == 'POST' and action != 'layers':
            category.artwork = original.artwork
    original_system = system_for(category)
    editor = 'editor' in request.POST
    layout = Layout(request.POST if editor else None, initial=category.layout)
    sample = DiplomaIssue(call='EA1TEST', serial=0)
    if action == 'layers':
        if not editor or not layout.is_valid():
            return JsonResponse({'errors': layout.errors}, status=400)
        name = request.POST.get('name', category.name)[:60] or _('Categoría')
        return JsonResponse({k: data_uri(img) for k, img in layers(
            layout.cleaned_data, award.name, name, sample, 'María López', preview=True)})

    use_shared = shared(category)
    method = system(award)
    sources = Diploma.objects.exclude(pk=category.pk)
    if not is_admin(request.user):
        sources = sources.filter(award__managers=request.user)
    source = None
    if action == 'copy' or 'source' in request.POST:
        key = request.POST.get('source', '')
        if not key.isascii() or not key.isdigit() or len(key) > 18:
            raise Http404
        source = get_object_or_404(sources.select_related('award'), pk=key)
        category.artwork = source.artwork
        category.layout = source.layout
        if not editor:
            layout = Layout(initial=category.layout)
    data = request.POST if request.method == 'POST' and action not in ('copy', 'settings') else None
    simple = data is not None and 'shared_method' in data
    if data is not None and not simple and use_shared and method == 'points':
        return HttpResponse(_('Las reglas han cambiado. Recarga la página.'), status=409)
    if simple:
        if not use_shared or data['shared_method'] != method:
            return HttpResponse(_('Las reglas han cambiado. Recarga la página.'), status=409)
        # Discard all per-category scoring inputs, even if a stale client sends them.
        data = data.copy()
        for key in list(data):
            if key not in ('name', 'reset', 'enabled', 'target'):
                del data[key]
        data['system'] = 'qso'
        data['minimum'] = data.get('target', '')
    if data is not None and not editor:
        data = data.copy()
        for key in ('days', 'pairs', *SCORING):
            data.setdefault(key, getattr(category, key))
    if data is not None:
        data = data.copy()
        # Older clients submit the full form without a system selector.
        data.setdefault('system', 'custom')
        data = system_data(data)
    if simple and method == 'points':
        data['system'] = 'points'
        data['points'] = data['minimum']
        data['minimum'] = '1'
    advanced = Advanced(data, award, category.rules)
    if advanced.is_valid():
        category.rules = advanced.rules()
        if simple and method == 'points':
            category.rules = {'system': 'shared'}
        elif data.get('system') == 'custom':
            category.rules['system'] = 'custom'
    form = DiplomaForm(data, request.FILES or None, instance=category)
    overlays = category.layout.get('overlays', [])
    if editor and action != 'layers':
        try:
            overlays = read_layers(request, category.layout, diploma=True)
        except forms.ValidationError as exc:
            layout.add_error(None, exc)
    if form.is_valid() and advanced.is_valid() and (not editor or layout.is_valid()):
        if editor:
            category.layout = dict(layout.cleaned_data)
            if overlays:
                category.layout['overlays'] = overlays
        if action == 'preview':
            return certificate(request, category, sample, 'María López')
        if request.POST.get('action') != 'save':
            raise Http404
        saved = form.save()
        if saved.enabled:
            transaction.on_commit(lambda: gallery_sample(saved, refresh=True))
        messages.success(request, _('Categoría guardada.'))
        return redirect('diploma-manage', pk=pk)
    target = data.get('target', '') if simple else getattr(category, target_field(method))
    if not category.pk and not original and not simple:
        target = ''
    style = layout.cleaned_data if editor and layout.is_valid() else defaults(category)
    label = category.name or _('Categoría')

    def make_layers():
        return {k: data_uri(img) for k, img in layers(
            style, award.name, label, sample, 'María López', preview=True)}

    plain = image_url(award, 'paper')
    if request.method == 'GET':
        preview = sample_layers('diploma', style, make_layers, award.name, label, sample.issued_at.date())
        design = original or category
        art = image_url(award, 'diploma', design.pk) if design.pk and design.artwork_bytes else plain
    else:
        preview = make_layers()
        art = data_uri(draft_artwork(category.artwork), 'JPEG') if category.artwork else plain
    return render(request, 'coordination/diploma_manage.html', dict(
        sources=sources.order_by('award__name', 'name').values('pk', 'award__name', 'name'),
        original=original, method=method, use_shared=use_shared, target=target,
        target_errors=form.errors.get(target_field(method)), source=source, layout=layout, overlays=overlays, layers=preview, art=art, plain=plain,
        award=award, advanced=advanced, original_system=original_system, form=form, tab='manage'))


def download(request, award, category_id, call, person):
    response, filename = issue_diploma(
        award.pk, category_id, call,
        reserve=reserve_issue,
        render=lambda category, issue: certificate(request, category, issue, person),
        record=record_diploma,
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


@never_cache
@require_http_methods(['GET', 'POST'])
def public(request, callsign=None, pk=None):
    award = get_object_or_404(Award, pk=callsign_award_id(callsign) if callsign else pk)
    if award.scheduled:
        raise Http404
    if request.method == 'GET' and 'sample' in request.GET:
        return thumbnail(award, request.GET['sample'])
    categories = published_categories(award)
    if not categories:
        raise Http404
    form = PublicLookup(request.POST if request.method == 'POST' else None)
    for category in categories:
        describe(category)
    if all(c.shared for c in categories):
        categories.sort(key=lambda c: c.points if award.diploma_rates else c.minimum)
    rates = award.diploma_rates if any(c.shared for c in categories) else {}
    progress = dict(earned_count=0, breakdown=[], total_points=0, totals=None, modes=[], grid=[])
    if delay := session_delay(request, 'diplomas', award.pk):
        return retry_response(delay)
    if form.is_valid():
        call = form.cleaned_data['call'].upper()
        if has_contact(award, call, form.cleaned_data['day']):
            if 'download' in request.POST:
                selected = next((c for c in categories if str(c.pk) == request.POST['download']), None)
                if not selected:
                    raise Http404
                with render_slot(request) as acquired:
                    if not acquired:
                        return retry_response(3, status=503)
                    award.refresh_from_db()
                    if award.scheduled or not has_contact(award, call, form.cleaned_data['day']):
                        raise Http404
                    return download(request, award, selected.pk, call, form.cleaned_data['person'])
            results, progress = diploma_progress(
                categories, call, contacts(award, call), rates,
                evaluate=evaluate, matrix=matrix, counts=counts, breakdown=mode_breakdown,
            )
            for category, result in zip(categories, results, strict=True):
                category.result = result
                category.earned = result['earned']
                category.score = result['points']
                category.percent = result['percent']
            progress.update(participant_summary(
                categories, results, progress['grid'], progress['modes'],
                discarded_pairs(award, call), award.band_plan(), scored=bool(rates),
            ))
    card = public_card(award)
    return render(request, 'coordination/diploma_public.html', dict(
        qsl_url=public_path(card) if card else '',
        logo='data:image/png;base64,' + base64.b64encode(card.public_logo).decode() if card and card.public_logo else '',
        public_title=card.public_title if card else '',
        public_description=card.public_description if card else '',
        closes_at=closing_time(award) if award.operating else None,
        award=award, categories=categories, form=form, standings_url=standings_path(award),
        rates=rates, searched=form.is_valid(), **progress))


@never_cache
@require_GET
def verify(request, token):
    issue = get_object_or_404(DiplomaIssue.objects.select_related('diploma__award').defer('diploma__artwork'),
                              token=token, diploma__enabled=True)
    if issue.diploma.award.scheduled:
        raise Http404
    valid = evaluate(issue.diploma, issue.call, contacts(issue.diploma.award, issue.call))['earned']
    return render(request, 'coordination/diploma_verify.html', dict(
        issue=issue, award=issue.diploma.award, valid=valid))
