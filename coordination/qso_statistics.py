"""Query adapter. Preserve the existing chart contract for templates and exports."""

from .contact_map import ContactMap
from .dxcc import resolve
from .reporting.contacts import (
    band_matrix as counts_matrix, chart_series as series, entity_rows as entity_rows,
    ranked as ranked, summarize_contacts,
)


def _colors(matrix, matrix_max):
    heat_stops = [
        (0.0, (49, 54, 149)),
        (0.25, (69, 117, 180)),
        (0.5, (116, 173, 209)),
        (0.7, (254, 224, 144)),
        (0.85, (253, 174, 97)),
        (1.0, (244, 109, 67)),
    ]

    def heat_style(count):
        if not count or not matrix_max:
            return '', '#fff'
        ratio = count / matrix_max
        left, right = heat_stops[0], heat_stops[-1]
        for index in range(1, len(heat_stops)):
            if ratio <= heat_stops[index][0]:
                left, right = heat_stops[index - 1], heat_stops[index]
                break
        position = (ratio - left[0]) / (right[0] - left[0] or 1)
        rgb = tuple(
            round(left[1][channel] + (right[1][channel] - left[1][channel]) * position)
            for channel in range(3)
        )
        return '#%02x%02x%02x' % rgb, ('#10131a' if ratio >= 0.58 else '#fff')

    for row in matrix:
        for cell in row['cells']:
            cell['color'], cell['text_color'] = heat_style(cell['count'])


def band_matrix(pair_counts):
    matrix, maximum = counts_matrix(pair_counts)
    _colors(matrix, maximum)
    return matrix, maximum


def _legacy_keys(charts):
    for item in charts['operators']:
        item['operator__username'] = item.pop('operator')
    return charts


def chart_series(bands, modes, operators, dates, hours):
    return _legacy_keys(series(bands, modes, operators, dates, hours))


def read_statistics(rows, ordering):
    fields = (
        'pk',
        'call',
        'gridsquare',
        'band',
        'mode',
        'operator__username',
        'qso_date',
        'time_on',
        'is_duplicate',
        'frequency',
    )
    stream = rows.order_by(*ordering).values_list(*fields)
    index, stats = summarize_contacts(
        stream.iterator(chunk_size=2000), resolve=resolve, locations=ContactMap()
    )
    _colors(stats['matrix'], stats['matrix_max'])
    return index, stats


def log_statistics(rows, ordering=('-qso_date', '-time_on', '-pk')):
    index, stats = read_statistics(rows, ordering)
    _legacy_keys(stats['charts'])
    return index, stats
