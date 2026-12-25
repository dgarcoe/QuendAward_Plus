from datetime import datetime, timezone

from django import forms
from django.conf import settings
from django.contrib.auth import HASH_SESSION_KEY, SESSION_KEY
from django.contrib.sessions.models import Session
from django.utils import timezone as clock
from django.utils.crypto import constant_time_compare
from django.utils.translation import gettext_lazy as tr

from .models import SecurityEvent
from .request_limits import client_address


class AppearanceForm(forms.Form):
    theme = forms.ChoiceField(
        label=tr('Tema'),
        choices=[
            ('dark', tr('Oscuro')),
            ('light', tr('Claro')),
            ('auto', tr('Según el dispositivo')),
        ],
    )
    size = forms.ChoiceField(
        label=tr('Tamaño de letra'),
        choices=[('normal', tr('Normal')), ('small', tr('Pequeño')), ('large', tr('Grande'))],
    )
    dense = forms.BooleanField(required=False, label=tr('Interfaz compacta'))
    collapsed = forms.BooleanField(required=False, label=tr('Contraer el menú lateral por defecto'))
    accessible = forms.BooleanField(
        required=False, label=tr('Tabla de actividad apta para daltonismo')
    )
    sound = forms.BooleanField(required=False, label=tr('Sonido al recibir mensajes de chat'))


def device_info(request):
    agent = request.headers.get('User-Agent', '')[:512]
    platform = next(
        (
            p
            for p in ('iPhone', 'iPad', 'Android', 'Windows', 'Chrome OS', 'Macintosh', 'Linux')
            if p in agent
        ),
        '—',
    )
    browsers = [
        ('Edg', 'Edge'),
        ('OPR/', 'Opera'),
        ('Firefox', 'Firefox'),
        ('FxiOS', 'Firefox'),
        ('Chrome', 'Chrome'),
        ('CriOS', 'Chrome'),
        ('Safari', 'Safari'),
    ]
    browser = next((name for token, name in browsers if token in agent), '—')
    return {'device': platform, 'browser': browser, 'ip': client_address(request)}


def active_sessions(request):
    user = request.user
    now = clock.now()
    cutoff = (
        SecurityEvent.objects.filter(operator_id=user.pk, kind__in=['revoke', 'disabled'])
        .order_by('-pk')
        .values_list('pk', flat=True)
        .first()
        or 0
    )
    auth_hash = user.get_session_auth_hash()
    # Only decode unexpired local sessions on the account page. Never expose a cookie key.
    for row in Session.objects.filter(expire_date__gt=now).iterator():
        current = row.pk == request.session.session_key
        data = request.session if current else row.get_decoded()
        if data.get(SESSION_KEY) != str(user.pk) or data.get('login_event', 0) <= cutoff:
            continue
        if not constant_time_compare(data.get(HASH_SESSION_KEY, ''), auth_hash):
            continue
        last = data.get('last_activity', 0)
        if (
            now.timestamp() - last >= settings.SESSION_IDLE_SECONDS
            or now.timestamp() - data.get('started', 0) >= settings.SESSION_COOKIE_AGE
        ):
            continue
        yield (
            row.pk,
            dict(
                data.get('device_info', {}),
                event=data['login_event'],
                current=current,
                last=datetime.fromtimestamp(last, timezone.utc),
            ),
        )


def close_sessions(request, target):
    keys = [
        key
        for key, info in active_sessions(request)
        if not info['current'] and target in ('others', str(info['event']))
    ]
    return Session.objects.filter(pk__in=keys).delete()[0]
