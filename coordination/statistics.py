"""Completed activation statistics, grouped by starting date/hour in UTC."""
from collections import defaultdict
from datetime import timezone
from .models import BANDS, MODES


def summarize(rows):
    groups = {key: defaultdict(lambda: {'count': 0, 'seconds': 0})
              for key in ('operator', 'date', 'pair', 'hour')}
    total = 0
    for row in rows:
        seconds = max(0, (row.ended_at - row.started_at).total_seconds())
        start = row.started_at.astimezone(timezone.utc)
        total += seconds
        for key, value in [('operator', row.operator.username), ('date', start.date()),
                           ('pair', (row.band, row.mode)), ('hour', start.hour)]:
            groups[key][value]['count'] += 1
            groups[key][value]['seconds'] += seconds

    def series(data, order, counts=False):
        maximum = max((v['count'] if counts else v['seconds'] for v in data.values()), default=0) or 1
        return [{'name': name, 'count': data[name]['count'],
                 'minutes': round(data[name]['seconds'] / 60, 1),
                 'width': round(100 * (data[name]['count'] if counts else data[name]['seconds']) / maximum, 2)}
                for name in order]

    return {'count': len(rows), 'total_minutes': round(total / 60, 1),
            'average_minutes': round(total / 60 / len(rows), 1) if rows else 0,
            'operator_count': len(groups['operator']),
            'operators': series(groups['operator'], sorted(groups['operator'], key=lambda k: (-groups['operator'][k]['seconds'], k))),
            'dates': series(groups['date'], sorted(groups['date']), counts=True),
            'hours': series(groups['hour'], range(24), counts=True),
            'band_modes': [{'band': band, 'cells': [dict(groups['pair'][(band, mode)],
                 minutes=round(groups['pair'][(band, mode)]['seconds'] / 60, 1)) for mode in MODES]}
                 for band in reversed(BANDS)], 'modes': MODES}
