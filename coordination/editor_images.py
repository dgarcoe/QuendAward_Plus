"""Private, revalidated thumbnails. Document rendering uses the original artwork."""

import json
from hashlib import sha256
from io import BytesIO

from django.contrib.auth.decorators import login_required
from django.core.cache.backends.locmem import LocMemCache
from django.core.exceptions import PermissionDenied
from django.db.models import IntegerField
from django.db.models.functions import Length
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.decorators.cache import cache_control
from django.views.decorators.http import condition, require_safe
from django.views.decorators.vary import vary_on_cookie
from PIL import Image, ImageOps

from . import diploma_layout, qsl_render
from .award_access import can_manage
from .models import Award, QSLCard

_thumbnails = LocMemCache('editor-thumbnails', {'OPTIONS': {'MAX_ENTRIES': 32}})
_FIELDS = {'front': 'front_artwork', 'back': 'artwork', 'logo': 'public_logo'}


def lightweight(queryset, *fields):
    # Both SQLite and PostgreSQL support LENGTH on binary columns.
    return queryset.defer(*fields).annotate(
        **{f'{field}_bytes': Length(field, output_field=IntegerField()) for field in fields}
    )


def image_url(award, kind, category=0):
    return reverse('editor-image', args=[award.pk, kind, category])


def _etag(request, pk, kind, category):
    award = get_object_or_404(Award, pk=pk)
    if not can_manage(request.user, award):
        raise PermissionDenied
    if kind == 'diploma' and category:
        raw = get_object_or_404(award.diplomas.only('artwork'), pk=category).artwork
    elif category and kind in ('front', 'back'):
        field = _FIELDS[kind]
        raw = getattr(get_object_or_404(award.qsl_cards.only(field), pk=category), field)
    elif category:
        raise Http404
    elif kind in ('paper', 'card'):
        raw = b''
    elif kind in ('front', 'back', 'logo'):
        field = _FIELDS[kind]
        raw = getattr(get_object_or_404(QSLCard.objects.only(field), award=award, starts=None), field)
    else:
        raise Http404
    if not raw and kind not in ('paper', 'card'):
        raise Http404
    digest = sha256(b'editor-v1:' + kind.encode())
    digest.update(raw or award.name.encode())
    request.editor_image = award, raw, digest.hexdigest()
    return digest.hexdigest()


def thumbnail(award, kind, raw):
    if kind == 'card':
        image = qsl_render.background(award, None)
    elif kind == 'paper':
        image = diploma_layout.background(None)
    else:
        size, color = ((1120, 792), '#102337') if kind == 'diploma' else ((1100, 700), '#0b2037')
        with Image.open(BytesIO(raw)) as original:
            original.draft('RGB', size)
            image = ImageOps.pad(original.convert('RGB'), size, color=color)
    image.thumbnail((1120, 792))
    out = BytesIO()
    image.save(out, 'JPEG', quality=85)
    return out.getvalue()


@login_required
@require_safe
@cache_control(private=True, no_cache=True, must_revalidate=True)
@vary_on_cookie
@condition(etag_func=_etag)
def editor_image(request, pk, kind, category):
    award, raw, key = request.editor_image
    if kind == 'logo':
        return HttpResponse(bytes(raw), content_type='image/png')
    content = _thumbnails.get(key)
    if content is None:
        content = thumbnail(award, kind, raw)
        _thumbnails.set(key, content, timeout=900)
    return HttpResponse(content, content_type='image/jpeg')


_layers = LocMemCache('editor-layers', {'OPTIONS': {'MAX_ENTRIES': 32}})


def sample_layers(kind, style, build, *labels):
    key = sha256(
        json.dumps([kind, style, *labels], sort_keys=True, default=str).encode()
    ).hexdigest()
    return _layers.get_or_set(key, build, timeout=300)
