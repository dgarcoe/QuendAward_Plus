import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .models import ExternalIdentity


def client():
    if not settings.OIDC_ISSUER:
        raise Http404
    from authlib.integrations.django_client import OAuth

    registry = OAuth()
    return registry.register(
        'authentik',
        client_id=settings.OIDC_CLIENT_ID,
        client_secret=settings.OIDC_CLIENT_SECRET,
        server_metadata_url=settings.OIDC_ISSUER.rstrip('/') + '/.well-known/openid-configuration',
        client_kwargs={'scope': 'openid', 'code_challenge_method': 'S256', 'timeout': 10},
    )


@never_cache
@require_GET
def start(request):
    return client().authorize_redirect(request, settings.OIDC_CALLBACK)


@never_cache
@require_GET
def callback(request):
    oauth = client()
    from authlib.integrations.base_client import OAuthError
    from authlib.jose.errors import JoseError
    from requests import RequestException

    try:
        token = oauth.authorize_access_token(request)
        claims = token.get('userinfo') if token.get('id_token') else None
    except (OAuthError, JoseError, RequestException, ValueError):
        logging.getLogger(__name__).warning('Authentik authorization failed')
        claims = None
    identity = None
    if claims and claims.get('iss') == settings.OIDC_ISSUER and claims.get('sub'):
        identity = ExternalIdentity.objects.select_related('operator').filter(
            issuer=settings.OIDC_ISSUER, subject=claims['sub'], operator__is_active=True,
        ).first()
    if identity is None or not isinstance(claims.get('exp'), int):
        from .security import record
        record('failed', source='OIDC')
        messages.error(request, 'No se pudo iniciar sesión con Authentik. Consulta con administración.')
        return redirect(reverse('login') + '?stopped=1')
    login(request, identity.operator, backend='django.contrib.auth.backends.ModelBackend')
    request.session['oidc_identity'] = identity.pk
    request.session['oidc_expiry'] = claims['exp']
    return redirect('dashboard')


class IdentityMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        identity = request.session.get('oidc_identity')
        if not identity and request.user.is_authenticated and not request.path_info.startswith('/admin/'):
            logout(request)
        elif identity and (
            request.session.get('oidc_expiry', 0) <= timezone.now().timestamp()
            or not ExternalIdentity.objects.filter(
                pk=identity, operator_id=request.user.pk, operator__is_active=True,
                issuer=settings.OIDC_ISSUER,
            ).exists()
        ):
            logout(request)
        return self.get_response(request)
