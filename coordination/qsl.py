"""Opt-in QSL cards. Public requests never accept a QSO primary key."""
import base64
import re
from contextlib import nullcontext
from datetime import date, time, timedelta
from io import BytesIO
from types import SimpleNamespace

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from django.http import Http404, HttpResponse, JsonResponse
from .design_layers import overlay_preview, read_layers
from .editor_images import image_url, lightweight, sample_layers
from .qsl_layout import Layout, SIZES, defaults, paint, data_uri
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _, gettext_lazy
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from PIL import Image, ImageOps

from .award_media import MAX_IMAGE_BYTES, validate_image
from .models import Award, QSLCard, QSLDownloadDay
from .services import can_manage, is_admin

from .render_queue import render_slot
from .request_limits import retry_response
from .public_lookup import Lookup, callsign_award_id, diploma_path, session_delay, public_path
from .qsl_periods import Period, available_cards, change_period
from .qsl_render import SIZE, background, draw_card

PER_CARD = 4
MAX_FRONT_BYTES = 10 * 1024 * 1024


class Design(forms.ModelForm):
    logo = forms.FileField(label=gettext_lazy("Logotipo"), required=False)
    reset_logo = forms.BooleanField(label=gettext_lazy("Eliminar logotipo"), required=False)
    front = forms.FileField(label=gettext_lazy("Imagen del anverso"), required=False)
    reset_front = forms.BooleanField(label=gettext_lazy("Recuperar el anverso predeterminado"), required=False)
    image = forms.FileField(label=gettext_lazy("Fondo del reverso"), required=False)
    reset = forms.BooleanField(label=gettext_lazy("Recuperar el fondo predeterminado"), required=False)

    class Meta:
        model = QSLCard
        fields = ['public_title', 'public_description', 'logo', 'reset_logo', 'front', 'reset_front', 'image', 'reset', 'horizontal', 'vertical', 'include_duplicates', 'enabled']
        widgets = {key: forms.NumberInput(attrs={'type': 'range', 'min': 0, 'max': 100})
                   for key in ('horizontal', 'vertical')}

    def clean_logo(self):
        file = self.cleaned_data['logo']
        if not file:
            return None
        raw = file.read(MAX_IMAGE_BYTES + 1)
        validate_image(raw)
        with Image.open(BytesIO(raw)) as src:
            logo = ImageOps.exif_transpose(src).convert('RGBA')
            logo.thumbnail((640, 320), Image.Resampling.LANCZOS)
            out = BytesIO()
            logo.save(out, 'PNG')
            return out.getvalue()

    def clean_image(self):
        return self.prepare(self.cleaned_data['image'])

    def clean_front(self):
        return self.prepare(self.cleaned_data['front'], max_bytes=MAX_FRONT_BYTES)

    @staticmethod
    def prepare(file, *, max_bytes=MAX_IMAGE_BYTES):
        if not file:
            return None
        raw = file.read(max_bytes + 1)
        validate_image(raw, max_bytes=max_bytes)
        with Image.open(BytesIO(raw)) as src:
            image = ImageOps.contain(ImageOps.exif_transpose(src).convert('RGB'), SIZE)
            out = BytesIO()
            image.save(out, 'JPEG', quality=94)
            return out.getvalue()

    def clean(self):
        data = super().clean()
        for key in ('horizontal', 'vertical'):
            if not 0 <= data.get(key, 0) <= 100:
                self.add_error(key, '0–100')
        for upload, reset, attr in [('logo', 'reset_logo', 'public_logo'), ('front', 'reset_front', 'front_artwork'), ('image', 'reset', 'artwork')]:
            if data.get(reset) and data.get(upload):
                self.add_error(upload, _('Elige una imagen o recupera el fondo predeterminado.'))
            elif data.get(reset):
                setattr(self.instance, attr, b'')
            elif data.get(upload):
                setattr(self.instance, attr, data[upload])
        return data


def logo_uri(card):
    if card.public_logo:
        return 'data:image/png;base64,' + base64.b64encode(card.public_logo).decode()
    return ''


@transaction.atomic
def record_download(card, fmt):
    field = {'PDF': 'pdf', 'FRONT': 'front', 'JPEG': 'back'}[fmt]
    QSLCard.objects.filter(pk=card.pk).update(downloads=F('downloads') + 1)
    daily, _created = QSLDownloadDay.objects.get_or_create(card=card, day=timezone.now().date())
    QSLDownloadDay.objects.filter(pk=daily.pk).update(**{field: F(field) + 1})


def download_stats(card):
    start = timezone.now().date() - timedelta(days=29)
    days = card.daily_downloads.order_by('-day') if card.pk else []
    stats = {'pdf': 0, 'front': 0, 'back': 0, 'days': [], 'recent': 0}
    for day in days:
        for field in ('pdf', 'front', 'back'):
            stats[field] += getattr(day, field)
        if day.day >= start:
            day.total = day.pdf + day.front + day.back
            stats['days'].append(day)
            stats['recent'] += day.total
    stats['legacy'] = max(0, card.downloads - stats['pdf'] - stats['front'] - stats['back'])
    return stats


@login_required
@never_cache
@require_http_methods(['GET', 'POST'])
def design(request, pk):
    award = get_object_or_404(Award, pk=pk)
    if not can_manage(request.user, award):
        raise PermissionDenied
    if request.POST.get('action') == 'overlay':
        return overlay_preview(request, award, diploma=False)
    cards = QSLCard.objects.filter(award=award)
    if request.method == 'GET' or request.POST.get('action') == 'layers':
        cards = lightweight(cards, 'front_artwork', 'artwork', 'public_logo')
    general = cards.filter(starts=None).first() or QSLCard(award=award)
    selected = request.GET.get('design')
    card = general
    if selected is not None:
        if not re.fullmatch(r'[0-9]{1,18}', selected):
            raise Http404
        card = get_object_or_404(cards, pk=selected, starts__isnull=False)
    link = request.build_absolute_uri(public_path(general)) if general.enabled else ''
    action = request.POST.get('action')
    period = Period(initial={key: getattr(card, key) for key in Period.base_fields})
    duplicate = Period(prefix='new')
    if action in ('duplicate', 'period', 'delete'):
        if action == 'duplicate':
            duplicate = Period(request.POST, prefix='new')
        else:
            period = Period(request.POST)
        changed = change_period(award, card, action, duplicate if action == 'duplicate' else period)
        if changed is not None:
            messages.success(request, _('Diseños actualizados.'))
            return redirect(request.path + (f'?design={changed}' if changed else ''))
    sources = QSLCard.objects.exclude(pk=card.pk)
    if not is_admin(request.user):
        sources = sources.filter(award__managers=request.user)
    source = None
    if action == 'copy' or 'source' in request.POST:
        source_id = request.POST.get('source', '')
        if not re.fullmatch(r'[0-9]{1,18}', source_id):
            raise Http404
        if action == 'layers':
            sources = sources.defer('front_artwork', 'artwork', 'public_logo')
        source = get_object_or_404(sources.select_related('award'), pk=source_id)
        # Keep the draft in memory. Recheck access on preview and save.
        attrs = ('layout', 'horizontal', 'vertical')
        if action != 'layers':
            attrs += ('front_artwork', 'artwork')
        for attr in attrs:
            setattr(card, attr, getattr(source, attr))
    submitted = request.method == 'POST' and action not in ('copy', 'duplicate', 'period', 'delete')
    editing = submitted and 'editor' in request.POST
    layout = Layout(request.POST if editing else None, initial=defaults(card))
    form = Design(request.POST if submitted else None, request.FILES or None, instance=card)
    overlays = card.layout.get('overlays', [])
    if editing and action != 'layers':
        try:
            overlays = read_layers(request, card.layout, diploma=False)
        except forms.ValidationError as exc:
            layout.add_error(None, exc)
    if action == 'layers':
        if not editing or not layout.is_valid():
            return JsonResponse({'errors': layout.errors}, status=400)
    elif submitted and form.is_valid() and (not editing or layout.is_valid()):
        if editing:
            card.layout = dict(layout.cleaned_data)
            if overlays:
                card.layout['overlays'] = overlays
        if action == 'preview_public':
            return public_page(request, card, Lookup(), preview=True)
        if action == 'save':
            card.save(update_fields=['public_title', 'public_description', 'public_logo', 'enabled', 'front_artwork', 'artwork', 'include_duplicates', 'horizontal', 'vertical', 'layout']
                      if card.pk else None)
            messages.success(request, _('QSL guardada.'))
            return redirect(request.get_full_path())
    sample = [SimpleNamespace(qso_date=date(2026, 1, 1), time_on=time(12+i, 30),
                              band=band, mode=mode, rst_sent=rst, rst_rcvd=rst)
              for i, (band, mode, rst) in enumerate([('20m', 'SSB', '59'), ('40m', 'CW', '599')])]
    if action in ('preview', 'preview_pdf') and form.is_valid() and (not editing or layout.is_valid()):
        if action == 'preview_pdf':
            return HttpResponse(draw_card(card, 'EA1TEST', sample, 1, 1, 'PDF'), content_type='application/pdf')
        return HttpResponse(draw_card(card, 'EA1TEST', sample, 1, 1), content_type='image/jpeg')
    style = layout.cleaned_data if editing and layout.is_valid() else defaults(card)
    def make_layers():
        return {key: data_uri(paint(style, key, 'EA1TEST', sample, 1, 1)) for key in SIZES}

    if action == 'layers':
        return JsonResponse(make_layers())
    plain = image_url(award, 'card')
    if request.method == 'GET':
        layers = sample_layers('qsl', style, make_layers)
        front = image_url(award, 'front', card.pk if selected else 0) if card.pk and card.front_artwork_bytes else plain
        back = image_url(award, 'back', card.pk if selected else 0) if card.pk and card.artwork_bytes else plain
        logo = image_url(award, 'logo') if card.pk and card.public_logo_bytes else ''
    else:
        # Unsaved drafts can differ from the stored artwork.
        layers = make_layers()
        logo = logo_uri(card)
        front = data_uri(background(award, card.front_artwork), 'JPEG') if card.front_artwork else plain
        back = data_uri(background(award, card.artwork), 'JPEG') if card.artwork else plain
    return render(request, 'coordination/qsl_design.html', dict(
        award=award, form=form, card=card, link=link, layout=layout, overlays=overlays, layers=layers,
        period=period, duplicate=duplicate, general=general,
        specials=cards.exclude(starts=None).order_by('starts').values('pk','title','starts','ends','enabled','downloads','cumulative'),
        sources=sources.order_by('award__name').values('pk', 'award__name', 'title'), source=source,
        stats=download_stats(card), logo=logo, front=front, background=back, plain=plain, tab='manage'))



@never_cache
@require_http_methods(['GET', 'POST'])
def public(request, token=None, callsign=None):
    if callsign is not None:
        award_id = callsign_award_id(callsign)
        if award_id is None:
            raise Http404
        lookup = {'award_id': award_id}
    else:
        lookup = {'token': token}
    lookup['starts'] = None
    card = get_object_or_404(QSLCard.objects.select_related('award').defer('artwork', 'front_artwork'),
                             enabled=True, **lookup)
    if card.award.scheduled:
        raise Http404
    form = Lookup(request.POST if request.method == 'POST' else None)
    if delay := session_delay(request, 'qsl', card.token):
        return retry_response(delay)
    if form.is_valid():
        call = form.cleaned_data['call'].upper()
        fmt = request.POST.get('format')
        downloading = fmt in ('JPEG', 'FRONT', 'PDF')
        with render_slot() if downloading else nullcontext(True) as acquired:
            if not acquired:
                return retry_response(3, status=503)
            if downloading:
                card = get_object_or_404(QSLCard.objects.select_related('award').defer('artwork', 'front_artwork'),
                                         pk=card.pk, enabled=True, **lookup)
                if card.award.scheduled:
                    raise Http404
            choices = available_cards(card, call, form.cleaned_data['day'])
            requested = request.POST.get('design')
            groups = []
            for item, rows in choices:
                if downloading and requested and requested != str(item.pk):
                    continue
                paginator = Paginator(rows, PER_CARD)
                if not paginator.count:
                    continue
                number = request.POST.get('page') if requested in (None, str(item.pk)) else 1
                page = paginator.get_page(number)
                groups.append((item, page))
            if not downloading or not groups:
                return public_page(request, card, form, groups=groups)
            item, page = groups[0]
            data = draw_card(item, call, page, page.number, page.paginator.num_pages, fmt)
        record_download(item, fmt)
        response = HttpResponse(data, content_type='application/pdf' if fmt == 'PDF' else 'image/jpeg')
        ext = {'PDF': 'pdf', 'FRONT': 'front.jpg', 'JPEG': 'back.jpg'}[fmt]
        suffix = f"-{item.pk}" if item.starts else ""
        response['Content-Disposition'] = f'attachment; filename="QSL-{call.replace("/", "-")}{suffix}-{page.number}.{ext}"'
        return response
    return public_page(request, card, form)


def public_page(request, card, form, groups=None, preview=False):
    diplomas_url = diploma_path(card.award) if not preview and card.award.diplomas.filter(enabled=True).exists() else ''
    return render(request, 'coordination/qsl_public.html', dict(diplomas_url=diplomas_url,
        award=card.award, logo=logo_uri(card), public_title=card.public_title,
        public_description=card.public_description, form=form, preview=preview, groups=groups, searched=groups is not None))
