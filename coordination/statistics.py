"""Completed activation statistics, grouped by starting date/hour in UTC."""
from collections import defaultdict
from datetime import timezone
from .radio_catalog import BANDS, MODES


def duration(seconds):
    minutes = int(max(0, seconds) // 60)
    hours, minutes = divmod(minutes, 60)
    return f'{hours}h {minutes}m' if hours else f'{minutes}m'


def summarize(rows):
    groups = {key: defaultdict(lambda: {'count': 0, 'seconds': 0})
              for key in ('operator', 'date', 'pair', 'hour', 'band', 'mode')}
    total = 0
    for row in rows:
        seconds = max(0, (row.ended_at - row.started_at).total_seconds())
        start = row.started_at.astimezone(timezone.utc)
        total += seconds
        for key, value in [('operator', row.operator.username), ('date', start.date()),
                           ('pair', (row.band, row.mode)), ('hour', start.hour), ('band', row.band), ('mode', row.mode)]:
            groups[key][value]['count'] += 1
            groups[key][value]['seconds'] += seconds

    def series(data, order, counts=False):
        maximum = max((v['count'] if counts else v['seconds'] for v in data.values()), default=0) or 1
        return [{'name': name, 'count': data[name]['count'],
                 'minutes': round(data[name]['seconds'] / 60, 1),
                 'hours': data[name]['seconds'] / 3600, 'duration': duration(data[name]['seconds']),
                 'width': round(100 * (data[name]['count'] if counts else data[name]['seconds']) / maximum, 2)}
                for name in order]

    result = {'count': len(rows), 'total_minutes': round(total / 60, 1),
            'average_minutes': round(total / 60 / len(rows), 1) if rows else 0,
            'total_duration': duration(total), 'average_duration': duration(total / len(rows)) if rows else '0m',
            'operator_count': len(groups['operator']),
            'operators': series(groups['operator'], sorted(groups['operator'], key=lambda k: (-groups['operator'][k]['seconds'], k))),
            'dates': series(groups['date'], sorted(groups['date']), counts=True),
            'hours': series(groups['hour'], range(24), counts=True),
            'band_modes': [{'band': band, 'cells': [dict(groups['pair'][(band, mode)],
                 minutes=round(groups['pair'][(band, mode)]['seconds'] / 60, 1)) for mode in MODES]}
                 for band in reversed(BANDS)], 'modes': MODES}

    result['bands'] = series(groups['band'], [b for b in BANDS if b in groups['band']])
    result['mode_times'] = series(groups['mode'], [m for m in MODES if m in groups['mode']])
    result['chart_data'] = {key: result[key] for key in ('dates', 'operators', 'bands', 'mode_times', 'hours')}
    return result
