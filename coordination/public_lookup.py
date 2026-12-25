"""Public callsign lookup shared by QSL cards and diplomas."""

import re
from django import forms
from django.core.cache import cache
from django.urls import reverse
from django.utils.translation import gettext_lazy

from .models import Award


class Lookup(forms.Form):
    call = forms.RegexField(r'^[A-Za-z0-9/.-]+$', max_length=20, label=gettext_lazy('Indicativo'))
    day = forms.DateField(
        label=gettext_lazy('Fecha del contacto (UTC)'),
        widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
    )


def callsign_award_id(name):
    # Avoid ambiguous case variants, unsafe path segments and legacy UUID URLs.
    if len(name) > 120 or not re.fullmatch(r'[A-Za-z0-9]+(?:[./-][A-Za-z0-9]+)*', name):
        return None
    if re.fullmatch(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}', name):
        return None
    ids = list(Award.objects.filter(name__iexact=name).values_list('pk', flat=True)[:2])
    return ids[0] if len(ids) == 1 else None


def diploma_path(award):
    if callsign_award_id(award.name) == award.pk:
        return reverse('diploma-public', args=[award.name.upper()])
    return reverse('diploma-id', args=[award.pk])


def public_path(card):
    name = card.award.name
    if callsign_award_id(name) == card.award_id:
        return reverse('qsl-callsign', args=[name.upper()])
    return reverse('qsl-public', args=[card.token])


def limit_exceeded(request, namespace, identifier):
    if request.method != 'POST':
        return False
    if not request.session.session_key:
        request.session.create()
    key = f'{namespace}:{identifier}:{request.session.session_key}'
    cache.add(key, 0, 60)
    return cache.incr(key) > 30
