"""Cross-worker quotas and admission control for public document rendering."""

import logging
from contextlib import contextmanager
from datetime import timedelta
from ipaddress import ip_address
from math import ceil
from threading import BoundedSemaphore
from unicodedata import normalize

from django.conf import settings
from django.contrib.auth.signals import user_login_failed
from django.db import connection, transaction
from django.dispatch import receiver
from django.http import HttpResponse
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.utils.deprecation import MiddlewareMixin
from django.utils.translation import gettext as _

from .models import RequestCounter

logger = logging.getLogger(__name__)
LOCAL_SLOTS = BoundedSemaphore(settings.PUBLIC_RENDER_SLOTS)
LOCK_NAMESPACE = 0x51415744
QSL_ROUTES = {'qsl-public', 'qsl-callsign'}
DIPLOMA_ROUTES = {'diploma-public', 'diploma-id'}


@receiver(user_login_failed, dispatch_uid='coordination.login_failure')
def log_failed_login(sender, request, **kwargs):
    route = getattr(getattr(request, 'resolver_match', None), 'view_name', None)
    if route in {'login', 'admin:login'}:
        logger.warning('Authentication failed on %s', route)


def client_address(request):
    peer = request.META.get('REMOTE_ADDR', '')
    # The supplied nginx location overwrites this single address. Never parse XFF here.
    forwarded = request.META.get('HTTP_X_REAL_IP') if settings.TRUST_REAL_IP else None
    for value in (forwarded, peer):
        if value:
            try:
                address = ip_address(value)
                return str(getattr(address, 'ipv4_mapped', None) or address)
            except ValueError:
                continue
    return 'unknown'


@transaction.atomic
def consume(scope, identity, maximum, seconds):
    """Return seconds to wait, or zero. Rejected requests do not extend the window."""
    key = salted_hmac('quota.' + scope, identity, algorithm='sha256').hexdigest()
    now = timezone.now()
    row, created = RequestCounter.objects.select_for_update().get_or_create(
        key=key, defaults={'attempts': 1, 'expires_at': now + timedelta(seconds=seconds)}
    )
    if created:
        return 0
    if row.expires_at <= now:
        row.attempts = 0
        row.expires_at = now + timedelta(seconds=seconds)
    if row.attempts >= maximum:
        return max(1, ceil((row.expires_at - now).total_seconds()))
    row.attempts += 1
    row.save(update_fields=['attempts', 'expires_at'])
    return 0


def retry_response(seconds, status=429):
    message = (
        _('El servidor está generando otros documentos. Reintenta en %(seconds)s segundos.')
        if status == 503
        else _('Demasiadas solicitudes. Reintenta en %(seconds)s segundos.')
    )
    text = message % {'seconds': seconds}
    return HttpResponse(
        text,
        status=status,
        content_type='text/plain; charset=utf-8',
        headers={'Retry-After': str(seconds), 'Cache-Control': 'no-store'},
    )


def budgets(request, route):
    ip = client_address(request)
    if route in {'login', 'admin:login'} and request.method == 'POST':
        # Isolate the technical account from operator login traffic.
        yield route + '.ip', ip, settings.LOGIN_IP_LIMIT, 300
        username = normalize('NFKC', request.POST.get('username', '')).strip().casefold()
        if username:
            yield route + '.pair', ip + '|' + username, settings.LOGIN_PAIR_LIMIT, 60
            yield route + '.account', username, settings.LOGIN_ACCOUNT_LIMIT, 300
    elif route == 'diploma-verify' or (
        route in QSL_ROUTES | DIPLOMA_ROUTES and request.method == 'POST'
    ):
        yield 'lookup', ip, settings.PUBLIC_QUERY_LIMIT, 60
        if route in QSL_ROUTES and request.POST.get('format') in ('JPEG', 'FRONT', 'PDF'):
            yield 'qsl', ip, settings.PUBLIC_DOWNLOAD_LIMIT, 60
        if route in DIPLOMA_ROUTES and 'download' in request.POST:
            yield 'diploma', ip, settings.PUBLIC_DOWNLOAD_LIMIT, 60


class RequestLimits(MiddlewareMixin):
    def process_view(self, request, view_func, view_args, view_kwargs):
        route = request.resolver_match.view_name
        for scope, identity, maximum, seconds in budgets(request, route):
            delay = consume(scope, identity, maximum, seconds)
            if delay:
                logger.info('Request quota reached: %s', scope)
                return retry_response(delay)
        return None


@contextmanager
def render_slot():
    """PostgreSQL session locks span PDF work without keeping a transaction open."""
    if connection.vendor != 'postgresql':
        acquired = LOCAL_SLOTS.acquire(blocking=False)
        try:
            yield acquired
        finally:
            if acquired:
                LOCAL_SLOTS.release()
        return
    with connection.cursor() as cursor:
        for index in range(settings.PUBLIC_RENDER_SLOTS):
            cursor.execute('SELECT pg_try_advisory_lock(%s, %s)', [LOCK_NAMESPACE, index])
            if cursor.fetchone()[0]:
                break
        else:
            yield False
            return
    try:
        yield True
    finally:
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_unlock(%s, %s)', [LOCK_NAMESPACE, index])
