from django import forms
from django.contrib.auth.forms import AuthenticationForm
from .models import BANDS, MODES

class CallsignAuthenticationForm(AuthenticationForm):
    username = forms.CharField(label="Indicativo", max_length=150)
    def clean_username(self):
        return self.cleaned_data["username"].strip().upper()

class ReservationForm(forms.Form):
    band = forms.ChoiceField(label="Banda", choices=[(x, x) for x in BANDS])
    mode = forms.ChoiceField(label="Modo", choices=[(x, x) for x in MODES])


class AwardForm(forms.ModelForm):
    class Meta:
        from .models import Award
        model = Award
        fields = ['name', 'description', 'start_date', 'end_date', 'is_active', 'is_restricted', 'managers', 'members']
        labels = {'name': 'Nombre del indicativo especial', 'description': 'Descripción',
                  'start_date': 'Fecha de inicio', 'end_date': 'Fecha de fin',
                  'is_active': 'Activo', 'is_restricted': 'Acceso restringido',
                  'managers': 'Gestores', 'members': 'Operadores autorizados'}
        widgets = {'description': forms.Textarea(attrs={'rows': 4}),
                   'start_date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
                   'end_date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')}

    def clean(self):
        data = super().clean()
        if data.get('start_date') and data.get('end_date') and data['end_date'] < data['start_date']:
            self.add_error('end_date', 'La fecha de fin debe ser posterior o igual a la de inicio.')
        return data
