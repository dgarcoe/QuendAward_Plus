"""Scoring policies independent of form handling and eligibility checks."""

from collections import Counter

from .scoring_modes import scoring_mode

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


def mode_breakdown(rows, modes, grid, rates):
    if not rates:
        return [], 0, grid
    counts = Counter(row[3] for row in rows)
    breakdown = []
    for mode in modes:
        n, value = counts[mode], rate(rates, mode)
        breakdown.append((mode, n, value, n * value))
    scored = [
        (band, [(n, n * rate(rates, mode)) for mode, n in zip(modes, cells)])
        for band, cells in grid
    ]
    return breakdown, sum(item[3] for item in breakdown), scored


def score(category, selected, totals):
    if category.rules.get('system') == 'shared':
        rates = category.award.diploma_rates
        return sum(rate(rates, row[3]) for row in selected)
    if shared(category):
        return totals['minimum']
    return legacy_score(category, selected, totals)


def legacy_score(category, selected, totals):
    rules = category.rules
    points = (
        totals['minimum'] * category.per_qso
        + totals['days'] * category.per_day
        + totals['pairs'] * category.per_pair
        + totals['bands'] * rules.get('per_band', 0)
        + totals['modes'] * rules.get('per_mode', 0)
    )
    for _call, day, band, mode in selected:
        points += rules.get('plus_' + band, 0) + rules.get('plus_' + mode, 0)
        if day.isoformat() == rules.get('special_day'):
            points += rules['extra']
    return points
