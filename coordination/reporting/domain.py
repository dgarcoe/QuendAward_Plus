"""Pure activity status, occupancy and reporting policies."""

from datetime import timedelta

from ..radio_catalog import BANDS, MODES


def radio_status(now, disabled, seen, hz):
    online = bool(not disabled and seen and seen >= now - timedelta(seconds=55))
    return online, f"{hz / 1000:.2f}" if online and hz else ""


def reservation_rate(count, started_at, now):
    seconds = (now - started_at).total_seconds()
    return round(count * 3600 / seconds, 1) if seconds >= 60 else None


def directory(items, selected_id, show):
    groups = {'current': [], 'previous': []}
    for item in items:
        key = 'current' if item.is_active and not item.finished else 'previous'
        groups[key].append(item)
    previous = show == 'previous' or (
        show is None and (
            (not groups['current'] and bool(groups['previous']))
            or any(item.pk == selected_id for item in groups['previous'])
        )
    )
    return {**groups, 'show_previous': previous, 'items': groups['previous' if previous else 'current']}


def occupancy(rows, operator_id, operating, plan):
    slots = {(row.band, row.mode): row for row in rows}
    matrix = [
        {
            'band': band,
            'cells': [
                {
                    'band': band,
                    'mode': mode,
                    'enabled': operating and mode in plan[band],
                    'reservation': slots.get((band, mode)),
                }
                for mode in MODES
            ],
        }
        for band in reversed(BANDS)
    ]
    own = next((row for row in rows if row.operator_id == operator_id), None)
    return {
        'reservations': rows,
        'own_slot': own,
        'free_count': sum(cell['enabled'] and cell['reservation'] is None
                          for row in matrix for cell in row['cells']),
        'matrix': matrix,
        'modes': MODES,
        'operator_count': len({row.operator_id for row in rows}),
        'band_count': len({row.band for row in rows}),
    }
