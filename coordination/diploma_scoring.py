"""Diploma scoring, eligibility and rankings without Django or database access."""

from collections import Counter
from dataclasses import dataclass, field
from itertools import groupby

from .scoring_modes import scoring_mode

DEFAULT_RATES = {'SSB': 5, 'CW': 10, 'FM': 5, 'FT8': 2, 'FT4': 2, 'RTTY': 5, 'PSK': 5}


@dataclass(frozen=True, kw_only=True)
class Criteria:
    name: str
    minimum: int = 1
    bands: int = 1
    modes: int = 1
    pairs: int = 1
    days: int = 1
    points: int = 0
    per_qso: int = 1
    per_day: int = 0
    per_pair: int = 0
    ranking: bool = False
    rules: dict = field(default_factory=dict)
    required: tuple[str, ...] = ()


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


def score(category, selected, totals, rates):
    if category.rules.get('system') == 'shared':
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


def counts(rows):
    return dict(
        minimum=len(rows),
        bands=len({r[2] for r in rows}),
        modes=len({r[3] for r in rows}),
        pairs=len({r[2:] for r in rows}),
        days=len({r[1] for r in rows}),
    )


def evaluate(category: Criteria, call, rows, *, rates, applies):
    rules = category.rules
    applicable = applies(rules.get('area'), call)
    selected = [
        r
        for r in rows
        if applicable
        and rules.get('valid_from', '') <= r[1].isoformat() <= rules.get('valid_to', '9999-12-31')
    ]
    totals = counts(selected)
    points = score(category, selected, totals, rates)
    missing = []
    ratios = [int(applicable)]
    for key, value in dict(totals, points=points).items():
        target = getattr(category, key)
        if value < target:
            missing.append((key, target - value))
            ratios.append(value / target)
    needed = category.required
    worked = {s for r in selected for s in r[2:]}
    pending = [s for s in needed if s not in worked]
    if needed:
        ratios.append((len(needed) - len(pending)) / len(needed))
    return dict(
        call=call,
        points=points,
        applicable=applicable,
        pending=pending,
        missing=missing,
        percent=int(100 * min(ratios)),
        earned=applicable and not missing and not pending,
        **totals,
    )


def leaderboard(category: Criteria, rows, *, rates, applies):
    """Rows must be grouped by callsign."""
    board = []
    for call, group in groupby(rows, key=lambda row: row[0]):
        result = evaluate(category, call, group, rates=rates, applies=applies)
        if result['minimum']:
            board.append(result)
    return rank_board(board)


def award_leaderboard(categories, contacts, *, rates, applies):
    """Read contacts in callsign order, buffering only one callsign at a time."""
    # Shared thresholds are comparable. Legacy requirements are evaluated independently.
    field = 'points' if rates else 'minimum'
    levels = sorted(
        (c for c in categories if shared(c)), key=lambda c: (-getattr(c, field), c.name)
    )
    legacy = [c for c in categories if not shared(c)]
    board = []
    for call, group in groupby(contacts, key=lambda row: row[0]):
        rows = list(group)
        points = sum(rate(rates, r[3]) for r in rows) if rates else len(rows)
        highest = next((getattr(c, field) for c in levels if points >= getattr(c, field)), None)
        earned = [c.name for c in levels if getattr(c, field) == highest]
        earned.extend(
            c.name
            for c in legacy
            if evaluate(c, call, rows, rates=rates, applies=applies)['earned']
        )
        board.append(dict(call=call, minimum=len(rows), points=points, earned=earned))
    return rank_board(board)


def rank_board(board):
    board.sort(key=lambda row: (-row['points'], row['call']))
    previous = None
    for i, row in enumerate(board, 1):
        if previous != row['points']:
            position, previous = i, row['points']
        row['position'] = position
    return board
