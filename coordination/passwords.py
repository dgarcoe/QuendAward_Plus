"""Self-service through Authentik's standard interactive flows."""
from urllib.parse import urljoin

import requests
from django.conf import settings
from django.contrib.auth.forms import PasswordChangeForm
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _
from django.views.decorators.debug import sensitive_variables

LOGIN = 'flows/executor/default-authentication-flow/'
CHANGE = 'flows/executor/default-password-change/'


class FlowError(Exception):
    pass


@sensitive_variables()
def exchange(session, path, **data):
    base = settings.LDAP_ISSUER.rstrip('/') + '/'
    url = base + 'api/v3/' + path
    # Automatic stages may each redirect back to the same executor.
    # Never forward credentials or cookies to a redirect target.
    for _step in range(8):
        headers = {'Referer': base, 'X-authentik-CSRF': session.cookies.get('authentik_csrf', '')}
        response = session.request('POST' if data else 'GET', url, json=data or None,
                                   headers=headers, allow_redirects=False, timeout=4)
        if response.status_code not in (302, 303) or urljoin(url, response.headers['Location']) != url:
            break
        data = {}
    if response.status_code != 200:
        raise FlowError
    result = response.json()
    if not isinstance(result, dict):
        raise FlowError
    return result


def finished(stage):
    return stage.get('component') == 'xak-flow-redirect' and stage.get('final_redirect', True) is True


@sensitive_variables()
def change_password(user, old, new):
    key = f'password-change:{user.pk}'
    if not cache.add(key, 1, 300) and cache.incr(key) > 5:
        raise ValidationError(_('Demasiados intentos. Espera cinco minutos.'))
    with requests.Session() as session:
        try:
            stage = exchange(session, LOGIN)
            if stage['component'] != 'ak-stage-identification':
                raise FlowError
            fields = {'uid_field': user.username}
            if stage.get('password_fields'):
                fields['password'] = old
            stage = exchange(session, LOGIN, component=stage['component'], **fields)
            if 'password' not in fields and stage['component'] == 'ak-stage-password':
                stage = exchange(session, LOGIN, component=stage['component'], password=old)
            elif 'password' not in fields:
                raise FlowError
            if stage.get('response_errors'):
                raise ValidationError(_('No se pudo validar la contraseña actual.'))
            if not finished(stage):
                raise FlowError
            me = exchange(session, 'core/users/me/')
            if me.get('original') or not user.externalidentity_set.filter(
                    issuer=settings.LDAP_ISSUER, subject=me['user']['uid']).exists():
                raise FlowError
            stage = exchange(session, CHANGE)
            if stage['component'] != 'ak-stage-prompt' or {
                    field['field_key'] for field in stage['fields']} != {'password', 'password_repeat'}:
                raise FlowError
            stage = exchange(session, CHANGE, component=stage['component'],
                             password=new, password_repeat=new)
            if stage.get('response_errors'):
                raise ValidationError(_('Authentik ha rechazado la contraseña nueva. Prueba con otra.'))
            if not finished(stage):
                raise FlowError
        finally:
            if session.cookies.get('authentik_session'):
                try:
                    exchange(session, 'flows/executor/default-invalidation-flow/')
                except (requests.RequestException, FlowError, ValueError, KeyError):
                    pass


class DirectoryPasswordForm(PasswordChangeForm):
    def clean_old_password(self):
        # Authentik verifies this after both new password fields pass validation.
        return self.cleaned_data['old_password']

    @sensitive_variables()
    def save(self):
        try:
            change_password(self.user, self.cleaned_data['old_password'], self.cleaned_data['new_password1'])
        except (requests.RequestException, FlowError, KeyError, TypeError, ValueError):
            raise ValidationError(_('No se pudo confirmar el cambio en Authentik. Comprueba el acceso antes de reintentar.')) from None
        # Rotate the Django session hash without storing a usable local password.
        self.user.set_unusable_password()
        self.user.save(update_fields=['password'])
        return self.user
