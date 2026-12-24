"""One scoring table per event. Empty rates mean one unit per valid contact."""

from django import forms
from django.utils.translation import gettext_lazy as _

from .models import Award
from .scoring_modes import scoring_mode
from .diploma_validation import validate_existing, validate_repetitions

DEFAULT_RATES = {'SSB': 5, 'CW': 10, 'FM': 5, 'FT8': 2, 'FT4': 2, 'RTTY': 5, 'PSK': 5}


def rate(rates, mode):
    return rates.get(scoring_mode(mode), 0)


def shared(category):
    return category.rules.get('system') == 'shared' or (
        not category.rules
        and not category.ranking
        and not category.points
        and (category.bands, category.modes, category.pairs, category.days) == (1, 1, 1, 1)
        and (category.per_qso, category.per_day, category.per_pair) == (1, 0, 0)
    )


def system(award):
    return 'points' if award.diploma_rates else 'qso'


def target_field(mode):
    return 'points' if mode == 'points' else 'minimum'


class SettingsForm(forms.Form):
    method = forms.ChoiceField(
        label=_('Sistema de concesión'),
        choices=[('qso', _('Por número de QSOs')), ('points', _('Por puntos'))],
    )
    duplicate_rule = forms.ChoiceField(
        label=_('Repeticiones'), choices=Award._meta.get_field('duplicate_rule').choices
    )

    def __init__(self, data, award, categories):
        self.award = award
        self.current = system(award)
        super().__init__(
            data, initial={'method': self.current, 'duplicate_rule': award.duplicate_rule}
        )
        self.rates = []
        self.targets = []
        for mode, value in DEFAULT_RATES.items():
            key = 'rate_' + mode
            self.fields[key] = forms.IntegerField(
                label=mode,
                min_value=0,
                max_value=10000,
                initial=award.diploma_rates.get(mode, value),
                required=False,
            )
            self.rates.append(self[key])
        self.categories = []
        self.legacy = []
        for item in categories:
            (self.categories if shared(item) else self.legacy).append(item)
        for item in self.categories:
            key = f'target_{item.pk}'
            self.fields[key] = forms.IntegerField(
                label=item.name, min_value=1, max_value=2147483647, required=False
            )
            self.targets.append(self[key])

    def clean(self):
        data = super().clean()
        method = data.get('method')
        if not method:
            return data
        self.values = {}
        if method == 'points':
            for mode in DEFAULT_RATES:
                key = 'rate_' + mode
                if data.get(key) is None:
                    self.add_error(key, _('Este campo es obligatorio.'))
                else:
                    self.values[mode] = data[key]
            if not any(self.values.values()):
                raise forms.ValidationError(_('Asigna puntos al menos a un criterio.'))
        rule = data.get('duplicate_rule')
        validate_existing(rule, self.legacy, self.values)
        for item in self.categories:
            key = f'target_{item.pk}'
            value = data.get(key) if method != self.current else getattr(item, target_field(method))
            if value is None:
                self.add_error(key, _('Este campo es obligatorio.'))
            else:
                validate_repetitions(
                    rule, {target_field(method): value}, {'system': 'shared'}, self.values
                )
        return data

    def save(self):
        # The caller locks the award for the entire transaction, including category updates.
        self.award.diploma_rates = self.values
        self.award.duplicate_rule = self.cleaned_data['duplicate_rule']
        self.award.save(update_fields=['diploma_rates', 'duplicate_rule'])
        if self.current != self.cleaned_data['method']:
            for item in self.categories:
                value = self.cleaned_data[f'target_{item.pk}']
                item.minimum = 1 if self.values else value
                item.points = value if self.values else 0
                item.rules = {'system': 'shared'} if self.values else {}
                item.save(update_fields=['minimum', 'points', 'rules'])
