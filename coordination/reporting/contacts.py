"""Build the chart payload in one pass over the visible log."""

from collections import Counter, defaultdict

from ..radio_catalog import BAND_LIMITS, BANDS, MODES


def band_matrix(pair_counts):
    matrix_max = max(pair_counts.values(), default=0)
    matrix = []
    log_bands = list(BANDS) + sorted({b for b, _ in pair_counts} - set(BANDS))
    log_modes = list(MODES) + sorted({m for _, m in pair_counts} - set(MODES))
    for band_name in log_bands:
        cells = []
        for mode_name in log_modes:
            count = pair_counts.get((band_name, mode_name), 0)
            cells.append({'mode': mode_name, 'count': count})
        if any(cell['count'] for cell in cells):
            matrix.append({'band': band_name, 'cells': cells})
    return matrix, matrix_max


def entity_rows(entities):
    dxcc = []
    for entity, prefixes in entities.items():
        entity_total = sum(prefixes.values())
        dxcc.append(
            {
                'entity': entity,
                'total': entity_total,
                'prefixes': [
                    {
                        'prefix': prefix,
                        'count': count,
                        'percent': round(count * 100 / max(entity_total, 1), 2),
                    }
                    for prefix, count in prefixes.most_common()
                ],
            }
        )
    dxcc.sort(key=lambda row: (-row['total'], row['entity']))
    dxcc_max = max((row['total'] for row in dxcc), default=1)
    for row in dxcc:
        row['percent'] = round(row['total'] * 100 / dxcc_max, 2)
    return dxcc


def ranked(counts, field):
    return [{field: label, 'count': count} for label, count in counts.most_common()]


def chart_series(bands, modes, operators, dates, hours):
    charts = {
        'bands': ranked(bands, 'band'),
        'modes': ranked(modes, 'mode'),
        'operators': ranked(operators, 'operator'),
        'dates': [],
    }
    cumulative = 0
    for day, count in sorted(dates.items()):
        cumulative += count
        charts['dates'].append({'qso_date': day, 'count': count, 'cumulative': cumulative})
    max_hour = max(hours.values(), default=1)
    charts['hours'] = [
        {'hour': hour, 'count': hours[hour], 'percent': round(hours[hour] * 100 / max_hour, 2)}
        for hour in range(24)
    ]
    return charts


def frequency_issue(band, frequency):
    """Missing information is not a mismatch. Skip SAT and unknown band plans."""
    if frequency is None:
        return 'missing'
    limits = BAND_LIMITS.get(band.lower())
    if limits and not limits[0] <= frequency <= limits[1]:
        return 'mismatch'
    return ''


def summarize_contacts(stream, *, resolve, locations):
    """Return statistics and a compact page index in log order from one ranking."""
    bands, modes, operators = Counter(), Counter(), Counter()
    dates, hours, pairs = Counter(), Counter(), Counter()
    entities = defaultdict(Counter)
    issues = Counter()
    duplicates = 0
    stations = set()
    index = []
    for pk, call, grid, band, mode, operator, day, instant, duplicate, frequency in stream:
        issues[frequency_issue(band, frequency)] += 1
        index.append((pk, duplicate))
        duplicates += bool(duplicate)
        bands[band] += 1
        modes[mode] += 1
        operators[operator] += 1
        dates[day] += 1
        hours[instant.hour] += 1
        pairs[band, mode] += 1
        stations.add(call)
        entity, prefix = resolve(call)
        locations.add(grid, entity, 1, band=band, mode=mode)
        entities[entity][prefix] += 1
    total = len(index)
    unique = len(stations)
    charts = chart_series(bands, modes, operators, dates, hours)
    matrix, matrix_max = band_matrix(pairs)
    dxcc = entity_rows(entities)
    active_days = len(charts['dates'])
    busiest = max(charts['dates'], key=lambda x: x['count'], default=None)
    peak = max(charts['hours'], key=lambda x: x['count'], default=None)
    summary = {
        'main_band': charts['bands'][0]['band'] if charts['bands'] else '—',
        'main_mode': charts['modes'][0]['mode'] if charts['modes'] else '—',
        'busiest': busiest,
        'average': round(total / active_days, 1) if active_days else 0,
        'peak': peak,
        'active_days': active_days,
    }
    chart_data = {
        'dates': [
            {'date': item['qso_date'], 'count': item['count'], 'cumulative': item['cumulative']}
            for item in charts['dates']
        ],
        'bands': charts['bands'],
        'modes': charts['modes'],
        'hours': charts['hours'],
        'matrix': matrix,
        'dxcc': dxcc,
        'map': locations.data(),
    }
    return index, {
        'qso_count': total,
        'valid_count': total - duplicates,
        'duplicate_count': duplicates,
        'mismatch_count': issues['mismatch'],
        'missing_frequency_count': issues['missing'],
        'unique_count': unique,
        'summary': summary,
        'dxcc': dxcc,
        'qso_chart_data': chart_data,
        'charts': charts,
        'matrix': matrix,
        'matrix_max': matrix_max,
    }
