import re
import uuid
from datetime import timedelta

from django.utils.translation import gettext_lazy as tr
from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .control import require_admin
from .web.panel import activity_context
from .dx_transport import send_spot
from .models import Award, DXClusterConfig, DXSpot, Operator, Reservation
from .services import require_access


class SpotDefaults(forms.Form):
    spotter = forms.CharField(label='Spotter', max_length=20, required=False,
        help_text=tr('Indicativo con el que se inicia sesión en el clúster. Puedes editarlo.'))

    comment = forms.CharField(label=tr('Comentario'), max_length=30, required=False,
        help_text=tr('Máximo 30 caracteres ASCII, sin acentos.'))

    def clean(self):
        data = super().clean()
        for field in ('spotter', 'spotted'):
            if data.get(field):
                data[field] = data[field].upper()
                if not re.fullmatch(r'[A-Z0-9]+(?:[/-][A-Z0-9]+)*', data[field]) or not any(c.isdigit() for c in data[field]):
                    self.add_error(field, 'Introduce un indicativo válido, sin espacios.')
        # Check raw input too: stripping must not hide an injected newline.
        for field in ('spotter', 'spotted', 'comment'):
            if field in self.fields and any(ord(c) < 32 or ord(c) > 126 for c in self.data.get(field, '')):
                self.add_error(field, 'Usa caracteres ASCII imprimibles, sin saltos de línea.')
        return data


class SpotForm(SpotDefaults):
    field_order = ['spotter', 'spotted', 'frequency', 'comment']
    spotted = forms.CharField(label=tr('Indicativo anunciado'), max_length=20)
    frequency = forms.DecimalField(label=tr('Frecuencia (kHz)'), min_value=0.1, max_value=999999.9,
        max_digits=7, decimal_places=1, widget=forms.NumberInput(attrs={'step': '0.1', 'placeholder': '14025.0'}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['spotter'].required = True


class ConfigForm(forms.ModelForm):
    port = forms.IntegerField(label=tr('Puerto'), min_value=1, max_value=65535)

    class Meta:
        model = DXClusterConfig
        fields = ['enabled', 'host', 'port']
        labels = {'enabled': tr('Habilitar envío de spots'), 'host': tr('Servidor del DX Cluster')}

    def clean_host(self):
        host = self.cleaned_data['host'].strip()
        if host and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.:-]*', host):
            raise ValidationError('Introduce un hostname o una dirección IP, sin URL ni espacios.')
        return host

    def clean(self):
        data = super().clean()
        if data.get('enabled') and not data.get('host'):
            self.add_error('host', 'Configura el servidor antes de habilitar los spots.')
        return data


def panel_context(user, award, form=None):
    return {'dx_form': form or SpotForm(initial={'spotter': user.preferences.get('spotter') or user.username, 'comment': user.preferences.get('comment', ''), 'spotted': award.name}),
            'dx_config': DXClusterConfig.objects.filter(pk=1).first(),
            'dx_reservation': Reservation.objects.filter(award=award, operator=user, ended_at__isnull=True).first(),
            'dx_spots': DXSpot.objects.filter(award=award).select_related('operator')[:5]}


@login_required
@never_cache
def configure(request):
    require_admin(request.user)
    config, _ = DXClusterConfig.objects.get_or_create(pk=1)
    form = ConfigForm(request.POST if request.method == 'POST' else None, instance=config)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, tr('Configuración del DX Cluster guardada.'))
        return redirect('dx-config')
    return render(request, 'coordination/dx_config.html', {'form': form, 'tab': 'admin', 'section': 'dx'})


def eligible(user, award):
    require_access(user, award)
    config = DXClusterConfig.objects.filter(pk=1, enabled=True).first()
    if not config or not config.host:
        raise ValidationError('El envío al DX Cluster no está configurado o está desactivado.')
    reservation = Reservation.objects.filter(operator=user, award=award, ended_at__isnull=True).first()
    if not award.operating or not reservation or not award.allows(reservation.band, reservation.mode):
        raise ValidationError('Necesitas una reserva activa en una banda y modo permitidos para enviar un spot.')
    return config, reservation


@login_required
@never_cache
@require_POST
def submit(request, pk):
    award = get_object_or_404(Award, pk=pk)
    require_access(request.user, award)
    form = SpotForm(request.POST)
    try:
        config, reservation = eligible(request.user, award)
        if not form.is_valid():
            context = activity_context(request, award)
            context.update(panel_context(request.user, award, form))
            context['dx_open'] = True
            return render(request, 'coordination/award.html', context)
        data = form.cleaned_data
        if request.POST.get('confirmed') != '1':
            payload = {'user': request.user.pk, 'award': pk, 'reservation': reservation.pk,
                       'endpoint': [config.host, config.port], 'data': {k: str(v) for k, v in data.items()},
                       'token': str(uuid.uuid4())}
            fields = dict(payload['data'], ticket=signing.dumps(payload, salt='dx-spot'))
            return render(request, 'coordination/confirm.html', {
                'award': award, 'tab': 'activity', 'title': tr('Confirmar envío al DX Cluster'),
                'prompt': f"Spotter: {data['spotter']} · {data['spotted']} · {data['frequency']} kHz · {reservation.band}/{reservation.mode} · {data['comment']} · Servidor: {config.host}:{config.port}",
                'fields': fields, 'cancel_url': reverse('award', args=[pk])})
        try:
            payload = signing.loads(request.POST.get('ticket', ''), salt='dx-spot', max_age=300)
        except signing.BadSignature:
            raise ValidationError('La confirmación ha caducado o no es válida. Revisa el spot de nuevo.')
        with transaction.atomic():
            user = Operator.objects.select_for_update().get(pk=request.user.pk)
            award = Award.objects.select_for_update().get(pk=pk)
            config, reservation = eligible(user, award)
            if (payload['user'] != user.pk or payload['award'] != pk or payload['reservation'] != reservation.pk
                    or payload['endpoint'] != [config.host, config.port]
                    or payload['data'] != {k: str(v) for k, v in data.items()}):
                raise ValidationError('Los datos o la reserva han cambiado. Revisa el spot de nuevo.')
            if DXSpot.objects.filter(token=payload['token']).exists():
                raise ValidationError('Este envío ya se ha procesado. Consulta el historial antes de repetirlo.')
            if DXSpot.objects.filter(operator=user, created_at__gte=timezone.now()-timedelta(seconds=30)).exists():
                raise ValidationError('Espera 30 segundos entre intentos de envío.')
            spot = DXSpot.objects.create(token=payload['token'], operator=user, award=award,
                band=reservation.band, mode=reservation.mode, endpoint=f'{config.host}:{config.port}', **data)
        # No database locks held while waiting for the network. The persisted token prevents duplicate delivery.
        status, result = send_spot(config, spot, settings.DX_CLUSTER_PASSWORD)
        DXSpot.objects.filter(pk=spot.pk).update(status=status, result=result)
        (messages.success if status == 'confirmed' else messages.warning)(request, result)
    except ValidationError as exc:
        messages.error(request, ' '.join(exc.messages))
    return redirect('award', pk=pk)
