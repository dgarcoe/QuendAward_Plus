"""Small public samples, independent from real issue numbers and download accounting."""
import logging
from io import BytesIO

from django.core.cache import cache
from django.http import Http404, HttpResponse

from ..diploma_render import compose_page
from ..models import DiplomaIssue
from ..render_queue import render_slot


def sample(category, *, refresh=False):
    key = f'diploma-sample-v1:{category.award_id}:{category.pk}'
    if not refresh:
        data = cache.get(key)
        if data:
            return data
    with render_slot() as acquired:
        if not acquired:
            return None
        try:
            page = compose_page(category, DiplomaIssue(call='EA1TEST', serial=0), '', None)
            page.thumbnail((560, 396))
            buf = BytesIO()
            page.convert('RGB').save(buf, 'JPEG', quality=82)
            data = buf.getvalue()
            cache.set(key, data, 300)
            return data
        except (OSError, ValueError, KeyError):
            logging.getLogger(__name__).exception('Cannot render diploma sample %s', category.pk)
            return None


def thumbnail(award, identifier):
    if not identifier.isascii() or not identifier.isdigit() or len(identifier) > 18:
        raise Http404
    category = award.diplomas.filter(pk=identifier, enabled=True).only('pk', 'award').first()
    if not category:
        raise Http404
    category.award = award
    data = sample(category)
    if not data:
        return HttpResponse(status=503, headers={'Retry-After': '5'})
    return HttpResponse(data, content_type='image/jpeg')
