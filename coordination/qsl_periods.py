"""Award-local QSL calendars and contact selection. ADIF dates are UTC."""

from django import forms
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _, gettext_lazy

from .models import Award, QSLCard, QSO


class Period(forms.Form):
    title = forms.CharField(max_length=80, label=gettext_lazy('Nombre del diseño'))
    starts = forms.DateField(
        label=gettext_lazy('Desde (UTC)'),
        widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
    )
    ends = forms.DateField(
        label=gettext_lazy('Hasta (UTC)'),
        required=False,
        widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
    )
    cumulative = forms.BooleanField(
        required=False, label=gettext_lazy('Incluir también estos QSOs en la general')
    )

    def clean(self):
        data = super().clean()
        start = data.get('starts')
        if start:
            data['ends'] = data.get('ends') or start
            if data['ends'] < start:
                self.add_error('ends', _('La fecha final es anterior al inicio.'))
        return data


@transaction.atomic
def change_period(award, card, action, period):
    # Serialize overlapping date checks, including simultaneous creations.
    Award.objects.select_for_update().get(pk=award.pk)
    cards = award.qsl_cards.all()
    if action != 'duplicate':
        card = get_object_or_404(cards, pk=card.pk, starts__isnull=False)
        if action == 'delete':
            card.delete()
            return ''
    if not period.is_valid():
        return None
    data = period.cleaned_data
    conflicts = cards.filter(starts__lte=data['ends'], ends__gte=data['starts'])
    if action == 'period':
        conflicts = conflicts.exclude(pk=card.pk)
    if conflicts.exists():
        period.add_error(None, _('El periodo coincide con otro diseño, incluso en borrador.'))
        return None
    if action == 'duplicate':
        cards.get_or_create(starts=None)
        fields = (
            'layout',
            'artwork',
            'front_artwork',
            'horizontal',
            'vertical',
            'include_duplicates',
        )
        card = QSLCard(award=award, **{key: getattr(card, key) for key in fields})
    for key, value in data.items():
        setattr(card, key, value)
    card.save(update_fields=list(data) if action == 'period' else None)
    return card.pk


def available_cards(general, call, day):
    award = general.award
    rows = QSO.objects.filter(award=award, call=call)
    specials = list(
        award.qsl_cards.filter(enabled=True, starts__isnull=False)
        .defer('artwork', 'front_artwork', 'public_logo')
        .order_by('starts')
    )
    repeated = set()
    valid = rows
    if award.duplicate_rule != 'none':
        duplicates = QSO.activity_duplicates(award).filter(call=call)
        valid = rows.exclude(pk__in=duplicates.values('pk'))
    if not specials:
        return [
            (
                general,
                (rows if general.include_duplicates else valid)
                .filter(qso_date=day)
                .order_by('time_on', 'pk'),
            )
        ]
    # Do not query the log once per design. Only load public fields for this call.
    if award.duplicate_rule != 'none':
        repeated = set(duplicates.values_list('pk', flat=True))
    groups = {item: [] for item in [general, *specials]}
    verified = False
    periods = iter(specials)
    current = next(periods, None)
    for row in rows.only('qso_date', 'time_on', 'band', 'mode', 'rst_sent', 'rst_rcvd').order_by(
        'qso_date', 'time_on', 'pk'
    ):
        while current and current.ends < row.qso_date:
            current = next(periods, None)
        special = current if current and current.starts <= row.qso_date else None
        targets = [special] if special else []
        if not special or special.cumulative:
            targets.append(general)
        for target in targets:
            if target.include_duplicates or row.pk not in repeated:
                groups[target].append(row)
                verified |= row.qso_date == day
    return groups.items() if verified else []
