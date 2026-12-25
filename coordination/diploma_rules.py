"""Category rules applied after the award-wide duplicate policy."""
from collections import Counter
from itertools import groupby

from django import forms
from django.utils.translation import gettext_lazy as _

from .diploma_scoring import rate, score, shared, system, target_field
from .dxcc import UNKNOWN, resolve
from .models import BANDS, MODES, QSO

# Continent labels from the same snapshot as cty.json (cty-license.txt).
EUROPE = {'Aland Islands', 'Albania', 'Andorra', 'Austria', 'Azores', 'Balearic Islands',
 'Bear Island', 'Belarus', 'Belgium', 'Bosnia-Herzegovina', 'Bulgaria',
 'Corsica', 'Crete', 'Croatia', 'Czech Republic', 'Denmark', 'Dodecanese',
 'England', 'Estonia', 'European Russia', 'European Turkey', 'Faroe Islands',
 'Fed. Rep. of Germany', 'Finland', 'France', 'Franz Josef Land', 'Gibraltar',
 'Greece', 'Guernsey', 'Hungary', 'ITU HQ', 'Iceland', 'Ireland', 'Isle of Man',
 'Italy', 'Jan Mayen', 'Jersey', 'Kaliningrad', 'Latvia', 'Liechtenstein',
 'Lithuania', 'Luxembourg', 'Malta', 'Market Reef', 'Moldova', 'Monaco',
 'Montenegro', 'Mount Athos', 'Netherlands', 'North Macedonia',
 'Northern Ireland', 'Norway', 'Poland', 'Portugal', 'Republic of Kosovo',
 'Romania', 'San Marino', 'Sardinia', 'Scotland', 'Serbia', 'Shetland Islands',
 'Sicily', 'Slovak Republic', 'Slovenia', 'Sov Mil Order of Malta', 'Spain',
 'Svalbard', 'Sweden', 'Switzerland', 'Ukraine', 'Vatican City',
 'Vienna Intl Ctr', 'Wales'}
SPAIN = {'Spain', 'Canary Islands', 'Balearic Islands', 'Ceuta & Melilla'}
AREAS = {'all': _('Todos'), 'es': _('España'), 'eu': _('Resto de Europa'), 'dx': _('Fuera de Europa')}
LABELS = {'minimum': 'QSOs', 'bands': _('Bandas distintas'), 'modes': _('Modos distintos'),
          'days': _('Días UTC distintos'), 'pairs': _('Combinaciones banda/modo'), 'points': _('Puntos')}


def date_field(label):
    return forms.DateField(label=label, required=False, widget=forms.DateInput(
        format='%Y-%m-%d', attrs={'type': 'date'}))


def bonus(label):
    return forms.IntegerField(label=label, min_value=0, max_value=10000, required=False)


class Advanced(forms.Form):
    area = forms.ChoiceField(label=_('Zona del corresponsal'), required=False)
    valid_from = date_field(_('Desde (UTC)'))
    valid_to = date_field(_('Hasta (UTC)'))
    special_day = date_field(_('Día especial (UTC)'))
    extra = bonus(_('Puntos extra por QSO ese día'))

    per_band = bonus(_('Por banda distinta'))
    per_mode = bonus(_('Por modo distinto'))

    def __init__(self, data, award, rules):
        super().__init__(data, initial={'area': 'all', **rules})
        self.award = award
        self.fields['area'].choices = list(AREAS.items())
        self.rows = []
        for label in BANDS + MODES:
            self.fields['need_'+label] = forms.BooleanField(required=False, label=label)
            self.fields['plus_'+label] = bonus(label)
            self.fields['need_'+label].widget.attrs['aria-label'] = f"{_('Obligatorio')} · {label}"
            self.fields['plus_'+label].widget.attrs['aria-label'] = f"{_('Puntos extra por QSO')} · {label}"
            self.rows.append((label, self['need_'+label], self['plus_'+label]))

    def clean(self):
        data = super().clean()
        start, end, day = (data.get(k) for k in ('valid_from', 'valid_to', 'special_day'))
        if start and end and start > end:
            self.add_error('valid_to', _('Intervalo no válido.'))
        if bool(day) != bool(data.get('extra')) or day and (start and day < start or end and day > end):
            self.add_error('special_day', _('Indica un día válido y su bonificación.'))
        for labels in (BANDS, MODES):
            if self.award.duplicate_rule == 'once' and sum(bool(data.get('need_'+k)) for k in labels) > 1:
                raise forms.ValidationError(_('La regla actual solo admite un QSO por corresponsal.'))
        return data

    def rules(self):
        return {k: v.isoformat() if hasattr(v, 'isoformat') else v
                for k, v in self.cleaned_data.items() if v and v != 'all'}


def required(rules, labels):
    return [k for k in labels if rules.get('need_'+k)]


def system_for(category):
    """Infer a safe editing mode for categories created before the selector."""
    if (category.rules.get('system') == 'custom'
            or any(getattr(category, key) > 1 for key in ('days', 'bands', 'modes', 'pairs'))
            or any(k.startswith('need_') or k in ('area', 'valid_from', 'valid_to', 'special_day', 'extra')
                   for k in category.rules)):
        return 'custom'
    if category.points:
        return 'points' if category.minimum == 1 else 'custom'
    if category.ranking or category.rules or (category.per_qso, category.per_day, category.per_pair) != (1, 0, 0):
        return 'custom'
    return 'qso'


def describe(category):
    category.system = system_for(category)
    category.shared = shared(category)
    r = category.rules
    category.area = AREAS.get(r.get('area'))
    category.required = required(r, BANDS + MODES)
    category.bonuses = [(k, r['plus_'+k]) for k in BANDS + MODES if r.get('plus_'+k)]


def contacts(award, call=None):
    rows = QSO.objects.filter(award=award)
    if call:
        rows = rows.filter(call=call)
    if award.duplicate_rule != 'none':
        duplicates = QSO.activity_duplicates(award)
        if call:
            duplicates = duplicates.filter(call=call)
        rows = rows.exclude(pk__in=duplicates.values('pk'))
    return rows.order_by('call').values_list('call', 'qso_date', 'band', 'mode')


def counts(rows):
    return dict(minimum=len(rows), bands=len({r[2] for r in rows}), modes=len({r[3] for r in rows}),
                pairs=len({r[2:] for r in rows}), days=len({r[1] for r in rows}))


def matrix(rows):
    pairs = Counter(r[2:] for r in rows)
    bands = list(dict.fromkeys(BANDS + sorted({b for b, m in pairs})))
    modes = list(dict.fromkeys(MODES + sorted({m for b, m in pairs})))
    modes = [m for m in modes if any(pairs[b, m] for b in bands)]
    return modes, [(b, [pairs[b, m] for m in modes]) for b in bands if any(pairs[b, m] for m in modes)]


def applies(area, call):
    if not area:
        return True
    entity = resolve(call)[0]
    return entity != UNKNOWN and area == ('es' if entity in SPAIN else 'eu' if entity in EUROPE else 'dx')


def evaluate(category, call, rows):
    rules = category.rules
    applicable = applies(rules.get('area'), call)
    selected = [r for r in rows if applicable and
                rules.get('valid_from', '') <= r[1].isoformat() <= rules.get('valid_to', '9999-12-31')]
    totals = counts(selected)
    points = score(category, selected, totals)
    missing = []
    ratios = [int(applicable)]
    for key, value in dict(totals, points=points).items():
        target = getattr(category, key)
        if value < target:
            missing.append((LABELS[key], target - value))
            ratios.append(value / target)
    needed = required(rules, BANDS + MODES)
    worked = {s for r in selected for s in r[2:]}
    pending = [s for s in needed if s not in worked]
    if needed:
        ratios.append((len(needed) - len(pending)) / len(needed))
    return dict(call=call, points=points, applicable=applicable, pending=pending, missing=missing,
                percent=int(100 * min(ratios)), earned=applicable and not missing and not pending, **totals)


def leaderboard(category):
    rows = contacts(category.award).iterator()
    board = []
    for call, group in groupby(rows, key=lambda row: row[0]):
        result = evaluate(category, call, group)
        if result['minimum']:
            board.append(result)
    return rank_board(board)


def award_leaderboard(award, categories):
    # Shared thresholds are comparable. Legacy requirements are evaluated independently.
    field = target_field(system(award))
    levels = sorted((c for c in categories if shared(c)), key=lambda c: (-getattr(c, field), c.name))
    legacy = [c for c in categories if not shared(c)]
    board = []
    for call, group in groupby(contacts(award).iterator(), key=lambda row: row[0]):
        rows = list(group)
        points = sum(rate(award.diploma_rates, r[3]) for r in rows) if award.diploma_rates else len(rows)
        highest = next((getattr(c, field) for c in levels if points >= getattr(c, field)), None)
        earned = [c.name for c in levels if getattr(c, field) == highest]
        earned.extend(c.name for c in legacy if evaluate(c, call, rows)['earned'])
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
