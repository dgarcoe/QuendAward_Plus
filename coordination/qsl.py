"""Opt-in QSL cards. Public requests never accept a QSO primary key."""
import base64
import re
from datetime import date, time, timedelta
from io import BytesIO
from types import SimpleNamespace

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from django.http import Http404, HttpResponse, JsonResponse
from .qsl_layout import Layout, SIZES, defaults, paint, data_uri
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _, gettext_lazy
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from PIL import Image, ImageDraw, ImageFont, ImageOps

from .award_media import MAX_IMAGE_BYTES, validate_image
from .models import Award, QSLCard, QSLDownloadDay, QSO
from .services import can_manage, is_admin

SIZE = (1650, 1050)
PER_CARD = 4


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
        return self.prepare(self.cleaned_data['front'])

    @staticmethod
    def prepare(file):
        if not file:
            return None
        raw = file.read(MAX_IMAGE_BYTES + 1)
        validate_image(raw)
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


class Lookup(forms.Form):
    call = forms.RegexField(r'^[A-Za-z0-9/.-]+$', max_length=20, label=gettext_lazy('Indicativo'))
    day = forms.DateField(label=gettext_lazy('Fecha del contacto (UTC)'),
                          widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}))


def label(draw, x, y, value, size, width, color='white'):
    font = ImageFont.load_default(size=size)
    while draw.textlength(value, font=font) > width and size > 12:
        size -= 2
        font = ImageFont.load_default(size=size)
    draw.text((x, y), value, font=font, fill=color, anchor='lm')

def background(award, artwork):
    canvas = Image.new('RGB', SIZE, '#0b2037')
    if artwork:
        with Image.open(BytesIO(artwork)) as src:
            fitted = ImageOps.contain(src, SIZE)
            canvas.paste(fitted, ((SIZE[0]-fitted.width)//2, (SIZE[1]-fitted.height)//2))
    draw = ImageDraw.Draw(canvas, 'RGBA')

    if not artwork:
        for radius in range(90, 1800, 75):
            draw.ellipse((1370-radius, 310-radius, 1370+radius, 310+radius),
                         outline=(75, 186, 233, 85), width=3)
        draw.ellipse((1350, 290, 1390, 330), fill='#ffb350')
        label(draw, 95, 125, 'AMATEUR RADIO   /   QSL', 34, 960, '#6dd9ef')
        label(draw, 85, 305, award.name, 176, 1160)
        label(draw, 95, 470, 'SPECIAL EVENT STATION', 35, 980, '#ffb350')

    return canvas


def draw_card(card, call, rows, number, pages, fmt='JPEG'):
    out = BytesIO()
    if fmt == 'FRONT':
        background(card.award, card.front_artwork).save(out, 'JPEG', quality=94, dpi=(300, 300))
        return out.getvalue()
    canvas = background(card.award, card.artwork)
    draw = ImageDraw.Draw(canvas, 'RGBA')
    if card.layout:
        layout = defaults(card)
        for key in SIZES:
            if key == 'note' and not layout['note_text']:
                continue
            layer = paint(layout, key, call, rows, number, pages)
            canvas.paste(layer, (layout[key+'_x'], layout[key+'_y']), layer)
    else:
        # Keep published cards unchanged until the manager saves the new layout.
        x, y = round(200*card.horizontal/100), round(600*card.vertical/100)
        draw.rounded_rectangle((x, y, x+1449, y+449), radius=25, fill=(5, 16, 31, 235))
        draw.rounded_rectangle((x+38, y+31, x+46, y+101), radius=4, fill='#ffb350')
        label(draw, x+70, y+66, 'QSL TO', 32, 150, '#6dd9ef')
        label(draw, x+245, y+66, call, 62, 1000)
        if pages > 1:
            label(draw, x+1280, y+66, f'{number} / {pages}', 26, 140)
        columns = [55, 360, 610, 840, 1070, 1260]
        for offset, title in zip(columns, ('DATE', 'UTC', 'BAND', 'MODE', 'RST TX', 'RST RX')):
            label(draw, x+offset, y+150, title, 26, 165, '#ffb350')
        for index, row in enumerate(rows):
            top = y+180+index*63
            draw.line((x+47, top, x+1400, top), fill='#37506b', width=2)
            values = (row.qso_date.isoformat(), row.time_on.strftime('%H:%M:%S'),
                      row.band, row.mode, row.rst_sent or '-', row.rst_rcvd or '-')
            for offset, end, value in zip(columns, columns[1:]+[1420], values):
                label(draw, x+offset, top+31, value, 35, end-offset-12)
    if fmt == 'PDF':
        front = background(card.award, card.front_artwork)
        front.save(out, 'PDF', save_all=True, append_images=[canvas], quality=94, resolution=300)
    else:
        canvas.save(out, 'JPEG', quality=94, dpi=(300, 300))
    return out.getvalue()


def callsign_award_id(name):
    # Avoid ambiguous case variants, unsafe path segments and legacy UUID URLs.
    if len(name) > 120 or not re.fullmatch(r'[A-Za-z0-9]+(?:[./-][A-Za-z0-9]+)*', name):
        return None
    if re.fullmatch(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}', name):
        return None
    ids = list(Award.objects.filter(name__iexact=name).values_list('pk', flat=True)[:2])
    return ids[0] if len(ids) == 1 else None


def diploma_path(award):
    if callsign_award_id(award.name) == award.pk:
        return reverse('diploma-public', args=[award.name.upper()])
    return reverse('diploma-id', args=[award.pk])


def public_path(card):
    name = card.award.name
    if callsign_award_id(name) == card.award_id:
        return reverse('qsl-callsign', args=[name.upper()])
    return reverse('qsl-public', args=[card.token])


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
    card = QSLCard.objects.filter(award=award).first() or QSLCard(award=award)
    link = request.build_absolute_uri(public_path(card)) if card.enabled else ''
    action = request.POST.get('action')
    sources = QSLCard.objects.exclude(award=award)
    if not is_admin(request.user):
        sources = sources.filter(award__managers=request.user)
    source = None
    if action == 'copy' or 'source' in request.POST:
        source_id = request.POST.get('source', '')
        if not re.fullmatch(r'[0-9]{1,18}', source_id):
            raise Http404
        source = get_object_or_404(sources.select_related('award'), pk=source_id)
        # Keep the draft in memory. Recheck access on preview and save.
        for attr in ('front_artwork', 'artwork', 'layout', 'horizontal', 'vertical'):
            setattr(card, attr, getattr(source, attr))
    submitted = request.method == 'POST' and action != 'copy'
    editing = submitted and 'editor' in request.POST
    layout = Layout(request.POST if editing else None, initial=defaults(card))
    form = Design(request.POST if submitted else None, request.FILES or None, instance=card)
    if action == 'layers':
        if not editing or not layout.is_valid():
            return JsonResponse({'errors': layout.errors}, status=400)
    elif submitted and form.is_valid() and (not editing or layout.is_valid()):
        if editing:
            card.layout = layout.cleaned_data
        if action == 'preview_public':
            return public_page(request, card, Lookup(), preview=True)
        if action == 'save':
            card.save(update_fields=['public_title', 'public_description', 'public_logo', 'enabled', 'front_artwork', 'artwork', 'include_duplicates', 'horizontal', 'vertical', 'layout']
                      if card.pk else None)
            messages.success(request, _('QSL guardada.'))
            return redirect('qsl-design', pk=pk)
    sample = [SimpleNamespace(qso_date=date(2026, 1, 1), time_on=time(12+i, 30),
                              band=band, mode=mode, rst_sent=rst, rst_rcvd=rst)
              for i, (band, mode, rst) in enumerate([('20m', 'SSB', '59'), ('40m', 'CW', '599')])]
    if action in ('preview', 'preview_pdf') and form.is_valid() and (not editing or layout.is_valid()):
        if action == 'preview_pdf':
            return HttpResponse(draw_card(card, 'EA1TEST', sample, 1, 1, 'PDF'), content_type='application/pdf')
        return HttpResponse(draw_card(card, 'EA1TEST', sample, 1, 1), content_type='image/jpeg')
    style = layout.cleaned_data if editing and layout.is_valid() else defaults(card)
    layers = {key: data_uri(paint(style, key, 'EA1TEST', sample, 1, 1)) for key in SIZES}
    if action == 'layers':
        return JsonResponse(layers)
    plain = data_uri(background(award, None), 'JPEG')
    front = data_uri(background(award, card.front_artwork), 'JPEG') if card.front_artwork else plain
    back = data_uri(background(award, card.artwork), 'JPEG') if card.artwork else plain
    return render(request, 'coordination/qsl_design.html', dict(
        award=award, form=form, card=card, link=link, layout=layout, layers=layers,
        sources=sources.order_by('award__name').values('pk', 'award__name'), source=source,
        stats=download_stats(card), logo=logo_uri(card), front=front, background=back, plain=plain, tab='manage'))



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
    card = get_object_or_404(QSLCard.objects.select_related('award').defer('artwork', 'front_artwork'),
                             enabled=True, **lookup)
    if card.award.scheduled:
        raise Http404
    form = Lookup(request.POST if request.method == 'POST' else None)
    page = None
    if request.method == 'POST':
        # Per-session backstop. Also limit requests at the reverse proxy.
        key = 'qsl:' + str(card.token) + ':' + str(request.session.session_key)
        if not request.session.session_key:
            request.session.create()
            key = 'qsl:' + str(card.token) + ':' + request.session.session_key
        cache.add(key, 0, 60)
        if cache.incr(key) > 30:
            return HttpResponse(_('Demasiadas consultas. Inténtalo en un minuto.'), status=429)
    if form.is_valid():
        call = form.cleaned_data['call'].upper()
        rows = QSO.objects.filter(award=card.award, call=call, qso_date=form.cleaned_data['day'])
        if not card.include_duplicates and card.award.duplicate_rule != 'none':
            duplicates = QSO.activity_duplicates(card.award).filter(call=call)
            rows = rows.exclude(pk__in=duplicates.values('pk'))
        page = Paginator(rows.order_by('time_on', 'pk'), PER_CARD).get_page(request.POST.get('page'))
        fmt = request.POST.get('format')
        if page and fmt in ('JPEG', 'FRONT', 'PDF'):
            data = draw_card(card, call, page, page.number, page.paginator.num_pages, fmt)
            record_download(card, fmt)
            response = HttpResponse(data, content_type='application/pdf' if fmt == 'PDF' else 'image/jpeg')
            ext = {'PDF': 'pdf', 'FRONT': 'front.jpg', 'JPEG': 'back.jpg'}[fmt]
            response['Content-Disposition'] = f'attachment; filename="QSL-{call.replace("/", "-")}-{page.number}.{ext}"'
            return response
    return public_page(request, card, form, page)


def public_page(request, card, form, page=None, preview=False):
    diplomas_url = diploma_path(card.award) if not preview and card.award.diplomas.filter(enabled=True).exists() else ''
    return render(request, 'coordination/qsl_public.html', dict(diplomas_url=diplomas_url,
        award=card.award, logo=logo_uri(card), public_title=card.public_title,
        public_description=card.public_description, form=form, preview=preview, page=page, searched=page is not None))
