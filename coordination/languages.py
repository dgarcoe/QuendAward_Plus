from django.conf import settings
from django.shortcuts import redirect
from django.utils import translation
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .models import Operator


class OperatorLanguageMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def process_view(self, request, view_func, view_args, view_kwargs):
        # Resolve by route name so subpath deployments and legacy links behave alike.
        if request.resolver_match.url_name in {
            'qsl-public', 'qsl-callsign', 'diploma-public', 'diploma-id',
            'diploma-verify', 'diploma-ranking', 'award-standings', 'award-standings-id',
        }:
            request.LANGUAGE_CODE = request.session.get('public_language', 'en')
            translation.activate(request.LANGUAGE_CODE)

    def __call__(self, request):
        language = (request.user.language if request.user.is_authenticated
                    else request.session.get('guest_language', settings.LANGUAGE_CODE))
        with translation.override(language):
            request.LANGUAGE_CODE = language
            response = self.get_response(request)
            response.setdefault('Content-Language', request.LANGUAGE_CODE)
            return response


@require_POST
def choose(request):
    language = request.POST.get('language')
    if language in dict(settings.LANGUAGES):
        if request.POST.get('scope') == 'public':
            request.session['public_language'] = language
        elif request.user.is_authenticated:
            Operator.objects.filter(pk=request.user.pk).update(language=language)
        else:
            request.session['guest_language'] = language
    destination = request.POST.get('next', '')
    if destination.startswith('/') and url_has_allowed_host_and_scheme(destination, {request.get_host()}):
        return redirect(destination)
    return redirect('dashboard')


CLIENT_STRINGS = (
    ' duplicados · ',
    ' importados · ',
    ' inválidos',
    ' mensajes sin leer',
    '% procesado',
    'Activaciones',
    'Activaciones por hora UTC',
    'Actualización automática activa · cada segundo',
    'Acumulados',
    'Diarios',
    'El mensaje citado ya no está disponible. Tu respuesta sigue en el editor.',
    'Eliminar',
    'Entidades DXCC: ',
    'Error de importación. Puedes volver a subir el archivo.',
    'Horas',
    'Horas y activaciones por fecha UTC',
    'Importación no disponible.',
    'La sesión o el acceso ha cambiado. Recarga la página para continuar.',
    'Mostrar contraseña',
    'No se pudo cargar el motor de gráficas. Recarga la página para reintentar.',
    'No se pudo confirmar el envío. Comprueba el historial antes de reintentar.',
    'Ocultar contraseña',
    'Pendiente de procesar',
    'Porcentaje del tiempo por modo',
    'Reconectando con el chat…',
    'Reconectando…',
    'Responder',
    'Sin conexión: los datos pueden estar desactualizados. Reintentando…',
    'Sin duración acumulada',
    'Tiempo por banda',
    'Tiempo por operador',
    'Todavía no hay QSOs para mostrar.',
    'Todavía no hay mensajes.',
    'UTC',
)


def client_catalog(request):
    return {'client_translations': {s: translation.gettext(s) for s in CLIENT_STRINGS}}
