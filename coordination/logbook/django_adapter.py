"""Translate activity rules into a single lazy SQL window."""

from django.db.models import Case, F, Q, Value, When, Window
from django.db.models.functions import RowNumber

from ..scoring_modes import ALIASES, PSK_PREFIXES
from .domain import duplicate_dimensions


def scoring_mode_expression():
    psk = Q()
    for prefix in PSK_PREFIXES:
        psk |= Q(mode__startswith=prefix)
    return Case(
        *(When(mode__in=aliases, then=Value(family)) for family, aliases in ALIASES.items()),
        When(psk, then=Value('PSK')),
        default=F('mode'),
    )


def activity_duplicates(rows, award):
    dimensions = duplicate_dimensions(
        award.duplicate_rule,
        uses_points=bool(award.diploma_rates),
        group_modes=award.group_scoring_modes,
    )
    if not dimensions:
        return rows.none()
    partition = [
        scoring_mode_expression() if field == 'mode_family' else field for field in dimensions
    ]
    return (
        rows.filter(award=award)
        .order_by()
        .annotate(
            position=Window(
                RowNumber(), partition_by=partition, order_by=['qso_date', 'time_on', 'pk']
            )
        )
        .filter(position__gt=1)
    )
