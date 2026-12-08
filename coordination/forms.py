from django import forms
from django.contrib.auth.forms import AuthenticationForm
from .models import BANDS, MODES, BAND_MODES

class CallsignAuthenticationForm(AuthenticationForm):
    username = forms.CharField(label="Indicativo", max_length=150)
    def clean_username(self):
        return self.cleaned_data["username"].strip().upper()

class ReservationForm(forms.Form):
    band = forms.ChoiceField(label="Banda", choices=[(x, x) for x in BANDS])
    mode = forms.ChoiceField(label="Modo", choices=[(x, x) for x in MODES])

    def __init__(self, *args, award=None, **kwargs):
        super().__init__(*args, **kwargs)
        if award is not None:
            self.fields['band'].choices = [(b, b) for b in BANDS if b in (award.allowed_bands or BANDS)]
            self.fields['mode'].choices = [(m, m) for m in MODES if m in (award.allowed_modes or MODES)]
            self.award = award

    def clean(self):
        data = super().clean()
        award = getattr(self, 'award', None)
        if award and data.get('band') and data.get('mode') and (not award.allows(data['band'], data['mode']) or data['mode'] not in BAND_MODES.get(data['band'], [])):
            raise forms.ValidationError('Esta combinación no está permitida para el indicativo especial.')
        return data


class AwardForm(forms.ModelForm):
    allowed_bands = forms.MultipleChoiceField(choices=(), required=False, widget=forms.SelectMultiple)
    allowed_modes = forms.MultipleChoiceField(choices=(), required=False, widget=forms.SelectMultiple)
    class Meta:
        from .models import Award
        model = Award
        fields = ['name', 'description', 'start_date', 'end_date', 'is_active', 'is_restricted', 'allowed_bands', 'allowed_modes', 'managers', 'members']
        labels = {'name': 'Nombre del indicativo especial', 'description': 'Descripción',
                  'start_date': 'Fecha de inicio', 'end_date': 'Fecha de fin',
                  'is_active': 'Activo', 'is_restricted': 'Acceso restringido',
                  'allowed_bands': 'Bandas permitidas', 'allowed_modes': 'Modos permitidos',
                  'managers': 'Gestores', 'members': 'Operadores autorizados'}
        widgets = {'description': forms.Textarea(attrs={'rows': 4}),
                   'start_date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
                   'end_date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
                   'allowed_bands': forms.SelectMultiple(), 'allowed_modes': forms.SelectMultiple()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['allowed_bands'].choices = [(band, band) for band in BANDS]
        self.fields['allowed_modes'].choices = [(mode, mode) for mode in MODES]
        if self.instance and self.instance.pk and not self.is_bound:
            self.initial['allowed_bands'] = self.instance.allowed_bands or []
            self.initial['allowed_modes'] = self.instance.allowed_modes or []
        self.fields['allowed_bands'].help_text = 'Si no seleccionas ninguna, se permiten todas las bandas compatibles.'
        self.fields['allowed_modes'].help_text = 'Si no seleccionas ninguno, se permiten todos los modos compatibles.'

    def clean_allowed_bands(self):
        return self.cleaned_data.get('allowed_bands') or []

    def clean_allowed_modes(self):
        return self.cleaned_data.get('allowed_modes') or []

    def clean(self):
        data = super().clean()
        if data.get('start_date') and data.get('end_date') and data['end_date'] < data['start_date']:
            self.add_error('end_date', 'La fecha de fin debe ser posterior o igual a la de inicio.')
        return data
