from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.views import LoginView
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.translation import gettext as tr
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST

from ..award_access import visible_awards
from ..preferences import AppearanceForm, active_sessions, close_sessions
from ..forms import CallsignAuthenticationForm
from ..models import Operator, TelegramAccount
from ..passwords import DirectoryPasswordForm
from ..services import release_own


class OperatorLoginView(LoginView):
    def get(self, request, *args, **kwargs):
        if settings.OIDC_ISSUER and 'stopped' not in request.GET:
            return redirect('oidc-start')
        return super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        if settings.OIDC_ISSUER:
            raise PermissionDenied
        return super().post(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), 'oidc_enabled': bool(settings.OIDC_ISSUER)}

    def form_valid(self, form):
        language = self.request.session.pop('guest_language', None)
        response = super().form_valid(form)
        if language:
            Operator.objects.filter(pk=self.request.user.pk).update(language=language)
        return response

    template_name = 'registration/login.html'
    authentication_form = CallsignAuthenticationForm
    redirect_authenticated_user = True


@login_required
@require_POST
def logout_view(request):
    release_own(request.user)
    logout(request)
    if settings.OIDC_ISSUER:
        messages.info(
            request, tr('Sesión cerrada en QuendAward. La sesión de Authentik puede seguir activa.')
        )
        return redirect(reverse('login') + '?stopped=1')
    return redirect('login')


@login_required
@never_cache
@sensitive_post_parameters()
def settings_view(request):
    data = request.POST if request.method == 'POST' else None
    from ..dx_cluster import SpotDefaults

    section = request.POST.get('section', 'password')
    if section == 'sessions':
        count = close_sessions(request, request.POST.get('target'))
        messages.success(request, tr('Sesiones cerradas: %(count)s') % {'count': count})
        return redirect(reverse('settings') + '#security')
    prefs = request.user.preferences
    panels = {'operation': SpotDefaults, 'appearance': AppearanceForm}
    forms = {
        key: cls(data if section == key else None, initial=prefs) for key, cls in panels.items()
    }
    if section in forms:
        selected = forms[section]
        if selected.is_valid():
            request.user.preferences = {**prefs, **selected.cleaned_data}
            request.user.save(update_fields=['preferences'])
            messages.success(request, tr('Preferencias guardadas.'))
            return redirect(reverse('settings') + '#' + section)
        data = None
    form = None
    if settings.LDAP_ISSUER:
        if (
            request.user.authentik_managed
            and not request.user.is_staff
            and not request.user.is_superuser
        ):
            form = DirectoryPasswordForm(request.user, data)
    elif not settings.OIDC_ISSUER:
        form = PasswordChangeForm(request.user, data)
    if data is not None:
        if form is None:
            raise PermissionDenied
        if form.is_valid():
            try:
                user = form.save()
            except ValidationError as error:
                form.add_error(None, error)
            else:
                update_session_auth_hash(request, user)
                messages.success(request, tr('Contraseña actualizada.'))
                return redirect(reverse('settings') + '#security')
    return render(
        request,
        'coordination/settings.html',
        {
            'tab': 'settings',
            **forms,
            'sessions': sorted(
                (info for _, info in active_sessions(request)),
                key=lambda item: item['last'],
                reverse=True,
            ),
            'form': form,
            'directory': bool(settings.LDAP_ISSUER),
            'telegram_enabled': bool(settings.TELEGRAM_BOT_TOKEN),
            'telegram': TelegramAccount.objects.filter(operator=request.user).first(),
            'telegram_awards': visible_awards(request.user),
        },
    )
