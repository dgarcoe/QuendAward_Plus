"""Validate the one-contact policy from every award and diploma editor."""

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from .models import BANDS, MODES

MINIMA = ('minimum', 'bands', 'modes', 'days', 'pairs')
SCORING = ('points', 'per_qso', 'per_day', 'per_pair')


def single_contact_points(data, rules, rates):
    if rules.get('system') == 'shared':
        return max(rates.values(), default=0)
    total = sum(data.get(k, 0) for k in SCORING[1:])
    for labels in (BANDS, MODES):
        choices = [k for k in labels if rules.get('need_' + k)] or labels
        total += max(rules.get('plus_' + k, 0) for k in choices)
    return total + sum(rules.get(k, 0) for k in ('extra', 'per_band', 'per_mode'))


def validate_repetitions(rule, data, rules, rates):
    if rule != 'once':
        return
    multiple = any(data.get(k, 1) > 1 for k in MINIMA)
    for labels in (BANDS, MODES):
        multiple |= sum(bool(rules.get('need_' + k)) for k in labels) > 1
    if multiple or data.get('points', 0) > single_contact_points(data, rules, rates):
        raise ValidationError(_('La regla actual solo admite un QSO por corresponsal.'))


def validate_existing(rule, categories, rates):
    if rule == 'once':
        for item in categories:
            data = {k: getattr(item, k) for k in MINIMA + SCORING}
            validate_repetitions(rule, data, item.rules, rates)
