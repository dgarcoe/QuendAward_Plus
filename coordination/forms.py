from functools import lru_cache
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, available_timezones
from django.utils import timezone
from django.utils.translation import gettext_lazy as tr
from django import forms
from django.contrib.auth.forms import AuthenticationForm
from .models import BANDS, MODES, BAND_MODES, AwardImage
from .award_media import MAX_IMAGE_BYTES, validate_image
from .adif import MAX_ADIF_BYTES

@lru_cache(maxsize=1)
def activity_zones():
    top = ['UTC', 'Europe/Madrid', 'Atlantic/Canary']
    return [(z, z) for z in top + sorted(z for z in available_timezones() if '/' in z and z not in top)]


class CallsignAuthenticationForm(AuthenticationForm):
    username = forms.CharField(label=tr("Indicativo"), max_length=150)
    def clean_username(self):
        return self.cleaned_data["username"].strip().upper()

class ReservationForm(forms.Form):
    band = forms.ChoiceField(label=tr("Banda"), choices=[(x, x) for x in BANDS])
    mode = forms.ChoiceField(label=tr("Modo"), choices=[(x, x) for x in MODES])

    def __init__(self, *args, award=None, **kwargs):
        super().__init__(*args, **kwargs)
        if award is not None:
            self.fields['band'].choices = [(b, b) for b in BANDS if b in (award.allowed_bands or BANDS)]
            self.fields['mode'].choices = [(m, m) for m in MODES if m in (award.allowed_modes or MODES)]
            self.award = award

    def clean(self):
        data = super().clean()
        award = getattr(self, 'award', None)
        if award and data.get('band') and data.get('mode') and not award.allows(data['band'], data['mode']):
            raise forms.ValidationError(tr('Esta combinación no está permitida para el indicativo especial.'))
        return data


class AwardForm(forms.ModelForm):
    activity_url = forms.URLField(
        label=tr('Web de la actividad en el radioclub'), required=False,
        help_text=tr('Se mostrará en la página pública de diplomas. Déjalo vacío para ocultar el enlace.'),
        max_length=500, assume_scheme='https',
        widget=forms.URLInput(attrs={'placeholder': 'https://ea1rkv.com/…'}),
    )

    def clean_activity_url(self):
        value = self.cleaned_data['activity_url']
        if value and urlsplit(value).username is not None:
            raise forms.ValidationError(tr('Introduce una URL sin credenciales.'))
        return value

    allowed_bands = forms.MultipleChoiceField(label=tr('Bandas permitidas'), choices=(), required=False, widget=forms.MultipleHiddenInput)
    allowed_modes = forms.MultipleChoiceField(label=tr('Modos permitidos'), choices=(), required=False, widget=forms.MultipleHiddenInput)
    allowed_slots = forms.MultipleChoiceField(label=tr('Combinaciones permitidas'), choices=(), required=False, widget=forms.MultipleHiddenInput)
    image = forms.FileField(label=tr('Imagen del indicativo especial'), required=False,
        help_text=tr('JPG, PNG o GIF. Máximo 5 MB y 20 megapíxeles. Al subir otra imagen se sustituye la actual.'),
        widget=forms.FileInput(attrs={'accept': 'image/jpeg,image/png,image/gif'}))
    remove_image = forms.BooleanField(label=tr('Quitar la imagen actual'), required=False)
    class Meta:
        from .models import Award
        model = Award
        fields = ['name', 'description', 'start_date', 'end_date', 'time_zone', 'qrz_link', 'activity_url', 'image', 'remove_image', 'is_active', 'is_restricted', 'sync_disabled', 'duplicate_rule', 'allowed_bands', 'allowed_modes', 'allowed_slots', 'managers', 'members']
        labels = {'name': tr('Nombre del indicativo especial'), 'description': tr('Descripción'),
                  'start_date': tr('Fecha de inicio'), 'end_date': tr('Fecha de fin'),
                  'sync_disabled': tr('Desactivar QuendaSync para este indicativo'), 'is_active': tr('Activo'), 'is_restricted': tr('Acceso restringido'),
                  'allowed_bands': tr('Bandas permitidas'), 'allowed_modes': tr('Modos permitidos'), 'allowed_slots': tr('Combinaciones permitidas'),
                  'qrz_link': tr('Enlace a la página QRZ'),
                  'managers': tr('Gestores'), 'members': tr('Operadores autorizados')}
        widgets = {'description': forms.Textarea(attrs={'rows': 4}),
                   'start_date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
                   'end_date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
                   'qrz_link': forms.URLInput(attrs={'placeholder': 'https://www.qrz.com/db/INDICATIVO'})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['time_zone'] = forms.ChoiceField(
            label=tr('Zona horaria de la actividad'), choices=activity_zones(), initial=self.instance.time_zone, required=False,
            help_text=tr('Apertura a las 00:00 del primer día y cierre al terminar el último. Los QSOs siguen en UTC.'))
        self.fields['duplicate_rule'].required = False
        self.fields['allowed_bands'].choices = [(band, band) for band in BANDS]
        self.fields['allowed_modes'].choices = [(mode, mode) for mode in MODES]
        self.fields['allowed_slots'].choices = [(f'{band}|{mode}', f'{band} · {mode}') for band in BANDS for mode in BAND_MODES[band]]
        if self.instance and self.instance.pk and not self.is_bound:
            self.initial['allowed_bands'] = self.instance.allowed_bands or []
            self.initial['allowed_modes'] = self.instance.allowed_modes or []
            self.initial['allowed_slots'] = [f'{band}|{mode}' for band, mode in (self.instance.allowed_slots or [])]
        self.fields['allowed_bands'].help_text = 'Sin casillas marcadas: todas las bandas. Marca solo las que quieras permitir.'
        self.fields['allowed_modes'].help_text = 'Sin casillas marcadas: todos los modos. Se respetan las combinaciones compatibles con cada banda.'
        self.has_image = bool(self.instance.pk and AwardImage.objects.filter(award_id=self.instance.pk).exists())
        if not self.has_image:
            self.fields.pop('remove_image')

    def clean_image(self):
        upload = self.cleaned_data.get('image')
        if upload:
            if upload.size > MAX_IMAGE_BYTES:
                raise forms.ValidationError(tr('La imagen debe ocupar como máximo 5 MB.'))
            self.image_bytes = upload.read(MAX_IMAGE_BYTES + 1)
            self.image_type = validate_image(self.image_bytes)
        return upload

    def _save_m2m(self):
        super()._save_m2m()
        if self.cleaned_data.get('remove_image'):
            AwardImage.objects.filter(award=self.instance).delete()
        elif self.cleaned_data.get('image'):
            AwardImage.objects.update_or_create(award=self.instance,
                defaults={'data': self.image_bytes, 'content_type': self.image_type})

    def clean_time_zone(self):
        return self.cleaned_data['time_zone'] or self.instance.time_zone

    def clean_duplicate_rule(self):
        from .diploma_validation import validate_existing

        rule = self.cleaned_data['duplicate_rule'] or self.instance.duplicate_rule
        if self.instance.pk and rule != self.instance.duplicate_rule:
            validate_existing(rule, self.instance.diplomas.defer('artwork'), self.instance.diploma_rates)
        return rule

    def clean_allowed_bands(self):
        return self.cleaned_data.get('allowed_bands') or []

    def clean_allowed_modes(self):
        return self.cleaned_data.get('allowed_modes') or []

    def clean_allowed_slots(self):
        result = []
        for value in self.cleaned_data.get('allowed_slots') or []:
            band, mode = value.split('|', 1)
            result.append([band, mode])
        return result

    def clean(self):
        data = super().clean()
        if (self.instance.pk and data.get('start_date') and data.get('time_zone')
                and data['start_date'] > timezone.now().astimezone(ZoneInfo(data['time_zone'])).date()
                and self.instance.reservation_set.filter(ended_at=None).exists()):
            self.add_error('start_date', tr('Libera las reservas antes de aplazar la actividad.'))
        if data.get('start_date') and data.get('end_date') and data['end_date'] < data['start_date']:
            self.add_error('end_date', 'La fecha de fin debe ser posterior o igual a la de inicio.')
        if data.get('image') and data.get('remove_image'):
            self.add_error('remove_image', 'Elige entre sustituir la imagen o quitarla.')
        if 'allowed_slots' in data and data['allowed_slots']:
            data['allowed_bands'] = sorted({x[0] for x in data['allowed_slots']}, key=BANDS.index)
            data['allowed_modes'] = sorted({x[1] for x in data['allowed_slots']}, key=MODES.index)
        elif 'allowed_bands' in data and 'allowed_modes' in data:
            bands, modes = data['allowed_bands'] or BANDS, data['allowed_modes'] or MODES
            if not any(mode in BAND_MODES[band] for band in bands for mode in modes):
                raise forms.ValidationError(tr('Selecciona al menos una combinación compatible de banda y modo.'))
        # MultipleHiddenInput omits an empty list from POST. Django then preserves
        # the previous JSONField value because the model field has a default,
        # instead of applying our documented "empty means all" semantics.
        self.instance.allowed_bands = data.get('allowed_bands', [])
        self.instance.allowed_modes = data.get('allowed_modes', [])
        self.instance.allowed_slots = data.get('allowed_slots', [])
        return data


class ADIFUploadForm(forms.Form):
    file = forms.FileField(label=tr('Archivo ADIF'), help_text=tr('Máximo 20 MB (.adi, .adif)'), widget=forms.FileInput(attrs={'accept': '.adi,.adif,text/plain'}))

    def clean_file(self):
        file = self.cleaned_data['file']
        if file.size > MAX_ADIF_BYTES: raise forms.ValidationError(tr('El archivo no puede superar 20 MB.'))
        return file
