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
