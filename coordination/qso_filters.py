"""Shared visibility and filters for the log and ADIF exports."""

from django import forms
from django.db.models import F, Q, Subquery, Value
from django.db.models.lookups import In

from .radio_catalog import BAND_LIMITS
from .award_access import can_manage, require_access
from .models import QSO


class LogFilters(forms.Form):
    operator = forms.IntegerField(required=False, min_value=1, max_value=2**63 - 1)
    date_from = forms.DateField(required=False)
    date_to = forms.DateField(required=False)
    call = forms.CharField(required=False)
    band = forms.CharField(required=False)
    mode = forms.CharField(required=False)


def scoped_log(user, award, params, *, for_export=False):
    """Share displayed rows, but keep the richer ADIF export owner-scoped."""
    require_access(user, award)
    rows = QSO.objects.filter(award=award)
    if for_export and not can_manage(user, award):
        rows = rows.filter(operator=user)
    filters = LogFilters(params)
    if not filters.is_valid():
        rows = rows.none()
    for field, lookup in [
        ('operator', 'operator_id'),
        ('call', 'call__icontains'),
        ('date_from', 'qso_date__gte'),
        ('date_to', 'qso_date__lte'),
        ('band', 'band'),
        ('mode', 'mode'),
    ]:
        value = filters.cleaned_data.get(field)
        if value:
            rows = rows.filter(**{lookup: value})
    quality = params.get('quality')
    if quality == 'missing':
        rows = rows.filter(frequency__isnull=True)
    elif quality == 'mismatch':
        outside = Q()
        for band, (low, high) in BAND_LIMITS.items():
            outside |= Q(band__iexact=band) & (Q(frequency__lt=low) | Q(frequency__gt=high))
        rows = rows.filter(outside)
    if award.duplicate_rule != 'none':
        rows = rows.annotate(
            is_duplicate=In(F('pk'), Subquery(QSO.activity_duplicates(award).values('pk')))
        )
        status = params.get('qso_status')
        if status in ('valid', 'duplicate'):
            rows = rows.filter(is_duplicate=status == 'duplicate')
            # The predicate already guarantees the flag for every returned row.
            rows = rows.annotate(is_duplicate=Value(status == 'duplicate'))
    else:
        rows = rows.annotate(is_duplicate=Value(False))
    return rows
