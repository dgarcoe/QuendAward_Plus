"""Session lifetime and administrative audit trail."""

from contextvars import ContextVar

from django.conf import settings
from django.contrib.auth import logout
from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.db.models.signals import m2m_changed, post_save, pre_save
from django.dispatch import receiver
from django.utils import timezone
from django.utils.translation import gettext_lazy as tr

from .preferences import device_info
from .models import Award, Operator, SecurityEvent

actor = ContextVar('audit_actor', default='Sistema')
LABELS = {
    'login': tr('Inicio de sesión'),
    'failed': tr('Acceso fallido'),
    'created': tr('Alta'),
    'disabled': tr('Baja'),
    'enabled': tr('Reactivación'),
    'granted': tr('Permiso concedido'),
    'removed': tr('Permiso retirado'),
    'manager': tr('Gestor asignado'),
    'unmanager': tr('Gestor retirado'),
    'revoke': tr('Cierre administrativo'),
    'scim': tr('Actualización SCIM'),
}
POLLING = {
    'activity-state',
    'notifications',
    'qso-progress',
    'chat-state',
    'chat-events',
    'chat-read',
    'chat-room-state',
    'chat-room-events',
    'chat-room-read',
}


def record(kind, user=None, detail='', source=None):
    return SecurityEvent.objects.create(
        kind=kind,
        actor=source or actor.get(),
        operator_id=user.pk if user else None,
        target=user.username if user else '',
        detail=detail[:255],
    )


@receiver(user_logged_in)
def started(sender, request, user, **kwargs):
    event = record('login', user, source=user.username)
    if request is not None:
        request.session['device_info'] = device_info(request)
        now = event.created.timestamp()
        request.session.update({'login_event': event.pk, 'started': now, 'last_activity': now})


@receiver(user_login_failed)
def failed(sender, credentials, **kwargs):
    # Only retain a known account, never the raw input.
    name = str(credentials.get('username') or '').strip().upper()
    user = Operator.objects.filter(username=name).first() if name else None
    record('failed', user, source='—')


class SessionPolicy:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            session = request.session
            now = timezone.now().timestamp()
            if (
                not session.get('login_event')
                or now - session.get('started', 0) >= settings.SESSION_COOKIE_AGE
                or now - session.get('last_activity', 0) >= settings.SESSION_IDLE_SECONDS
                or SecurityEvent.objects.filter(
                    kind__in=['revoke', 'disabled'],
                    operator_id=request.user.pk,
                    pk__gt=session['login_event'],
                ).exists()
            ):
                logout(request)
        token = actor.set(request.user.username if request.user.is_authenticated else 'Sistema')
        try:
            return self.get_response(request)
        finally:
            actor.reset(token)

    def process_view(self, request, view, args, kwargs):
        if request.user.is_authenticated and request.resolver_match.url_name not in POLLING:
            request.session['device_info'] = device_info(request)
            request.session['last_activity'] = timezone.now().timestamp()


ROLES = ('is_coordinator', 'is_staff', 'is_superuser', 'backup_access')


@receiver(pre_save, sender=Operator)
def before_save(sender, instance, raw, update_fields, **kwargs):
    fields = {'is_active', *ROLES}
    if update_fields is not None:
        fields.intersection_update(update_fields)
    instance._security_before = None
    if not raw and fields and instance.pk:
        instance._security_before = sender.objects.filter(pk=instance.pk).values(*fields).first()


@receiver(post_save, sender=Operator)
def after_save(sender, instance, raw, created, **kwargs):
    if raw:
        return
    if created:
        record('created', instance)
    before = instance._security_before or {}
    if 'is_active' in before and before['is_active'] != instance.is_active:
        record('enabled' if instance.is_active else 'disabled', instance)
    for field in ROLES:
        value = getattr(instance, field)
        if (created and value) or (field in before and before[field] != value):
            record('granted' if value else 'removed', instance, field)


@receiver(m2m_changed, sender=Award.managers.through)
def managers(sender, instance, action, reverse, model, pk_set, **kwargs):
    if action not in ('post_add', 'pre_remove', 'pre_clear'):
        return
    related = instance.managed_awards if reverse else instance.managers
    rows = related.all() if action == 'pre_clear' else related.filter(pk__in=pk_set)
    for row in rows:
        user, award = (instance, row) if reverse else (row, instance)
        record('manager' if action == 'post_add' else 'unmanager', user, award.name)
