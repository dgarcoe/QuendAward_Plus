"""Application administration: operator accounts and activity in the same shell."""
from django.conf import settings
from .award_access import is_admin
from .services import close_active
from django.utils.translation import gettext_lazy as tr
from django import forms
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import SetPasswordForm, UserCreationForm
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.core.paginator import Paginator
from django.views.decorators.http import require_POST
from .models import SecurityEvent
from .security import record, LABELS
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from .models import Award, Operator, Reservation


class NewOperatorForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = Operator
        fields = ('username', 'operator_name', 'email', 'is_coordinator')
        labels = {'username': tr('Indicativo'), 'operator_name': tr('Nombre del operador'),
                  'email': tr('Correo electrónico'), 'is_coordinator': tr('Administrador de QuendAward')}

    def clean_username(self):
        return self.cleaned_data['username'].strip().upper()


class EditOperatorForm(forms.ModelForm):
    class Meta:
        model = Operator
        fields = ('operator_name', 'email', 'is_active', 'is_coordinator')
        labels = {'operator_name': tr('Nombre del operador'), 'email': tr('Correo electrónico'),
                  'is_active': 'Cuenta activa', 'is_coordinator': tr('Administrador de QuendAward')}


def require_admin(user):
    if not is_admin(user):
        raise PermissionDenied


def require_edit(actor, target):
    require_admin(actor)
    if not actor.is_superuser and (target.is_staff or target.is_superuser or (target.backup_access and actor.pk != target.pk)):
        raise PermissionDenied('Solo un superusuario puede gestionar esta cuenta protegida.')


@login_required
@never_cache
def panel(request):
    require_admin(request.user)
    section = request.GET.get('section', 'operators')
    if section == 'security' and request.method == 'GET':
        events = SecurityEvent.objects.order_by('-pk')
        page = Paginator(events, 50).get_page(request.GET.get('page'))
        for event in page:
            event.label = LABELS.get(event.kind, event.kind)
        return render(request, 'coordination/control.html', {
            'tab': 'admin', 'section': section, 'events': page,
            'sync': events.filter(kind='scim').first(),
        })
    if section not in ('operators', 'blocks', 'awards'):
        section = 'operators'
    if (settings.LDAP_ISSUER or settings.OIDC_ISSUER) and request.method == "POST":
        raise PermissionDenied
    form = NewOperatorForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, tr('Operador creado.'))
        return redirect('control')
    return render(request, 'coordination/control.html', {
        'tab': 'admin', 'section': section, 'sso': bool((settings.LDAP_ISSUER or settings.OIDC_ISSUER)), 'form': form,
        'operators': Operator.objects.order_by('username'),
        'blocks': Reservation.objects.filter(ended_at__isnull=True).select_related('operator', 'award'),
        'awards': Award.objects.order_by('name')})


@login_required
@never_cache
@transaction.atomic
def edit_operator(request, pk):
    require_admin(request.user)
    operator = get_object_or_404(Operator.objects.select_for_update(), pk=pk)
    require_edit(request.user, operator)
    form = EditOperatorForm(request.POST if request.method == 'POST' else None, instance=operator)
    if operator.authentik_managed or (settings.LDAP_ISSUER or settings.OIDC_ISSUER) and not operator.is_staff:
        form.fields.pop('is_active', None)
    if operator.pk == request.user.pk:
        # Do not let an administrator lock themselves out or demote themselves here.
        form.fields.pop('is_active', None)
        form.fields.pop('is_coordinator')
    if request.method == 'POST' and form.is_valid():
        operator = form.save()
        if not operator.is_active:
            close_active(Reservation.objects.filter(operator=operator), request.user)
        messages.success(request, tr('Operador actualizado.'))
        return redirect('control')
    return render(request, 'coordination/operator_form.html', {
        'tab': 'admin', 'operator': operator, 'form': form, 'title': f'Editar operador · {operator.username}'})


@login_required
@never_cache
def password(request, pk):
    operator = get_object_or_404(Operator, pk=pk)
    require_edit(request.user, operator)
    if (settings.LDAP_ISSUER or settings.OIDC_ISSUER) or operator.authentik_managed:
        raise PermissionDenied('Contraseña gestionada por Authentik.')
    form = SetPasswordForm(operator, request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        operator = form.save()
        if operator.pk == request.user.pk:
            update_session_auth_hash(request, operator)
        messages.success(request, tr('Contraseña actualizada.'))
        return redirect('control')
    return render(request, 'coordination/operator_form.html', {
        'tab': 'admin', 'operator': operator, 'form': form, 'title': f'Cambiar contraseña · {operator.username}'})


@login_required
@require_POST
@transaction.atomic
def revoke_sessions(request, pk):
    require_admin(request.user)
    target = get_object_or_404(Operator.objects.select_for_update(), pk=pk)
    require_edit(request.user, target)
    if target.pk == request.user.pk:
        raise PermissionDenied
    record('revoke', target)
    messages.success(request, tr('Se han revocado las sesiones de QuendAward.'))
    return redirect('control')
