"""Public progress and numbered certificates for a special callsign."""
from io import BytesIO

import qrcode
from PIL import Image, ImageDraw, ImageFont, ImageOps
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, F, Max, Sum
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _, gettext_lazy
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_GET

from .award_media import MAX_IMAGE_BYTES, validate_image
from .models import Award, Diploma, DiplomaIssue, QSO
from .qsl import Lookup, callsign_award_id, diploma_path
from .services import can_manage

SIZE = (2100, 1485)


class DiplomaForm(forms.ModelForm):
    image = forms.FileField(required=False, label=gettext_lazy('Fondo del diploma'))
    reset = forms.BooleanField(required=False, label=gettext_lazy('Recuperar el fondo predeterminado'))

    class Meta:
        model = Diploma
        fields = ['name', 'minimum', 'bands', 'modes', 'image', 'reset', 'enabled']
        widgets = {key: forms.NumberInput(attrs={'min': 1}) for key in ('minimum', 'bands', 'modes')}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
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
        for key in ('minimum', 'bands', 'modes'):
            if data.get(key) == 0:
                self.add_error(key, _('El mínimo es 1.'))
        if self.instance.award.duplicate_rule == 'once' and any(
                data.get(k, 1) > 1 for k in ('minimum', 'bands', 'modes')):
            raise forms.ValidationError(_('La regla actual solo admite un QSO por corresponsal.'))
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


def progress(award, call):
    rows = QSO.objects.filter(award=award, call=call)
    if award.duplicate_rule != 'none':
        duplicates = QSO.activity_duplicates(award).filter(call=call)
        rows = rows.exclude(pk__in=duplicates.values('pk'))
    return rows.aggregate(minimum=Count('pk'), bands=Count('band', distinct=True),
                          modes=Count('mode', distinct=True))


def eligible(category, totals):
    return all(totals[key] >= getattr(category, key) for key in ('minimum', 'bands', 'modes'))


def certificate(request, category, issue):
    page = Image.new('RGB', SIZE, '#102337')
    pen = ImageDraw.Draw(page, 'RGBA')
    if category.artwork:
        with Image.open(BytesIO(category.artwork)) as src:
            fitted = ImageOps.contain(src, SIZE)
            page.paste(fitted, ((SIZE[0]-fitted.width)//2, (SIZE[1]-fitted.height)//2))
        pen.rounded_rectangle((230, 185, 1870, 1300), 30, fill=(9, 26, 44, 220))
    else:
        for x, y in ((-150, 1280), (2250, 205)):
            for r in range(200, 1900, 85):
                pen.ellipse((x-r, y-r, x+r, y+r), outline=(81, 170, 192, 34), width=3)
        for margin, width in ((50, 5), (68, 2)):
            pen.rectangle((margin, margin, 2100-margin, 1485-margin), outline='#dcbb7a', width=width)

    def text(y, value, size, color='#f4f8ff', x=1050, width=1490):
        font = ImageFont.truetype('DejaVuSans-Bold.ttf', size)
        if pen.textlength(value, font=font) > width:
            font = font.font_variant(size=max(10, int(size * width / pen.textlength(value, font=font))))
        pen.text((x, y), value, font=font, anchor='mm', fill=color)

    gold = '#f6cc82'
    text(295, 'A M A T E U R   R A D I O   ·   A W A R D', 36, gold)
    text(460, category.award.name, 145)
    text(615, category.name, 78, gold)
    pen.line((650, 710, 1450, 710), fill=gold, width=3)
    text(855, issue.call, 148)
    text(1090, f'Nº {issue.serial:05d}', 56, gold, 890)
    text(1185, issue.issued_at.strftime('%Y-%m-%d UTC'), 36, x=890)
    if issue.pk:
        url = request.build_absolute_uri(reverse('diploma-verify', args=[issue.token]))
        qr = qrcode.QRCode(box_size=1, border=4)
        qr.add_data(url)
        code = qr.make_image().convert('RGB')
        side = code.width * max(1, 268 // code.width)
        page.paste(code.resize((side, side), Image.Resampling.NEAREST), (1510-side//2, 1120-side//2))
    else:
        text(1120, _('Vista previa'), 40, gold, 1510, 400)
    buf = BytesIO()
    page.save(buf, 'PDF', resolution=180, quality=95)
    return HttpResponse(buf.getvalue(), content_type='application/pdf')


@login_required
@never_cache
@require_http_methods(['GET', 'POST'])
def manage(request, pk, category_id=None):
    award = get_object_or_404(Award, pk=pk)
    if not can_manage(request.user, award):
        raise PermissionDenied
    category = (get_object_or_404(award.diplomas, pk=category_id)
                if category_id else Diploma(award=award))
    form = DiplomaForm(request.POST if request.method == 'POST' else None, request.FILES, instance=category)
    if request.method == 'POST' and form.is_valid():
        if request.POST.get('action') == 'preview':
            return certificate(request, category, DiplomaIssue(call='EA1TEST', serial=0))
        if request.POST.get('action') != 'save':
            raise Http404
        form.save()
        messages.success(request, _('Categoría guardada.'))
        return redirect('diploma-manage', pk=pk)
    categories = award.diplomas.defer('artwork').annotate(
        issued=Count('issues'), downloads=Sum('issues__downloads', default=0)
    ).order_by('minimum', 'bands', 'modes', 'name')
    link = request.build_absolute_uri(diploma_path(award)) if award.diplomas.filter(enabled=True).exists() else ''
    return render(request, 'coordination/diploma_manage.html', dict(
        award=award, categories=categories, link=link, form=form, tab='manage'))


@transaction.atomic
def download(request, award, category_id, call):
    # Serialize numbering per category and recheck the published rules on POST.
    category = get_object_or_404(Diploma.objects.select_for_update(), award=award,
                                 pk=category_id, enabled=True)
    if not eligible(category, progress(award, call)):
        raise PermissionDenied
    issue = category.issues.filter(call=call).first()
    if not issue:
        last = category.issues.aggregate(last=Max('serial'))['last'] or 0
        issue = category.issues.create(call=call, serial=last + 1)
    response = certificate(request, category, issue)
    category.issues.filter(pk=issue.pk).update(downloads=F('downloads') + 1)
    response['Content-Disposition'] = f'attachment; filename="Diploma-{category.pk}-{issue.serial:05d}.pdf"'
    return response


@never_cache
@require_http_methods(['GET', 'POST'])
def public(request, callsign=None, pk=None):
    award = get_object_or_404(Award, pk=callsign_award_id(callsign) if callsign else pk)
    categories = list(award.diplomas.filter(enabled=True).defer('artwork'))
    if not categories:
        raise Http404
    form = Lookup(request.POST if request.method == 'POST' else None)
    totals = None
    if request.method == 'POST':
        if not request.session.session_key:
            request.session.create()
        key = f'diplomas:{award.pk}:{request.session.session_key}'
        cache.add(key, 0, 60)
        if cache.incr(key) > 30:
            return HttpResponse(_('Demasiadas consultas. Inténtalo en un minuto.'), status=429)
    if form.is_valid():
        call = form.cleaned_data['call'].upper()
        if award.qsos.filter(call=call, qso_date=form.cleaned_data['day']).exists():
            if 'download' in request.POST:
                selected = next((c for c in categories if str(c.pk) == request.POST['download']), None)
                if not selected:
                    raise Http404
                return download(request, award, selected.pk, call)
            totals = progress(award, call)
            for category in categories:
                category.earned = eligible(category, totals)
                category.percent = int(100 * min(1, *(totals[k] / getattr(category, k)
                                                      for k in ('minimum', 'bands', 'modes'))))
    return render(request, 'coordination/diploma_public.html', dict(
        award=award, categories=categories, form=form, totals=totals, searched=form.is_valid()))


@never_cache
@require_GET
def verify(request, token):
    issue = get_object_or_404(DiplomaIssue.objects.select_related('diploma__award').defer('diploma__artwork'),
                              token=token, diploma__enabled=True)
    valid = eligible(issue.diploma, progress(issue.diploma.award, issue.call))
    return render(request, 'coordination/diploma_verify.html', dict(
        issue=issue, award=issue.diploma.award, valid=valid))
