import re
import uuid
from html import unescape
from html.entities import html5
from datetime import date, time
from decimal import Decimal, InvalidOperation

from .radio_catalog import ADIF_BAND_RANGES

MAX_ADIF_BYTES = 20 * 1024 * 1024


def parse(text):
    """Compatibility iterator for callers constructing individual QSOs."""
    for row in records(text):
        yield {**row, 'batch_id': uuid.uuid4()}


def records(text):
    """Yield validated contact data without persistence identifiers."""
    if '<eoh>' in text.lower():
        text = re.split(r'<eoh>', text, flags=re.I, maxsplit=1)[1]
    for raw in re.split(r'<eor\s*/?>', text, flags=re.I):
        row = normalize_contact(read_fields(raw))
        if row is not None:
            yield row


def read_fields(raw):
    fields = {}
    pos = 0
    while True:
        match = re.search(r'<([^:>]+):(\d+)(?::[^>]*)?>', raw[pos:], re.I)
        if not match:
            break
        start = pos + match.end()
        length = int(match.group(2))
        end = start + length
        if end > len(raw):
            break
        fields[match.group(1).lower()] = raw[start:end].strip()
        pos = end
    return fields


def band_for_frequency(freq):
    return next((name for name, low, high in ADIF_BAND_RANGES if low <= freq <= high), '')


# Decode only complete entities, after consuming the original ADIF field length.
_ENTITY = re.compile(r'&(#(?:[0-9]{1,10}|[xX][0-9a-fA-F]{1,8})|[A-Za-z][A-Za-z0-9]{0,31});')


def _decode_entity(match):
    token = match[1]
    if token.startswith('#'):
        return unescape(match[0])
    return html5.get(token + ';', match[0])


def _description(value, limit):
    return _ENTITY.sub(_decode_entity, value).replace('\x00', '')[:limit]


def _optional_code(value, limit):
    # A shortened report or grid could mean something different.
    return value if len(value) <= limit and '\x00' not in value else ''


def normalize_contact(fields):
    call = fields.get('call', '').upper()
    d, t = fields.get('qso_date', ''), fields.get('time_on', '')
    if not call or len(d) != 8 or not d.isdigit() or len(t) < 4 or not t[:4].isdigit():
        return None
    band = fields.get('band', '').lower()
    try:
        freq = Decimal(fields.get('freq', '')) if fields.get('freq') else None
    except InvalidOperation:
        freq = None
    if freq is not None and (not freq.is_finite() or not 0 < freq < 10000000):
        freq = None
    if not band and freq:
        band = band_for_frequency(freq)
    mode = fields.get('submode') or fields.get('mode', '')
    mode = mode.upper()
    # Never truncate the identity of a QSO. Count malformed rows as invalid.
    if not band or not mode or len(call) > 20 or len(band) > 10 or len(mode) > 20:
        return None
    if any('\x00' in value for value in (call, band, mode)):
        return None
    try:
        qso_date = date(int(d[:4]), int(d[4:6]), int(d[6:]))
        time_on = time(int(t[:2]), int(t[2:4]), int(t[4:6]) if len(t) >= 6 else 0)
    except ValueError:
        return None
    return {
        'call': call,
        'band': band,
        'mode': mode,
        'qso_date': qso_date,
        'time_on': time_on,
        'frequency': freq,
        'rst_sent': _optional_code(fields.get('rst_sent', ''), 10),
        'rst_rcvd': _optional_code(fields.get('rst_rcvd', ''), 10),
        'name': _description(fields.get('name', ''), 120),
        'qth': _description(fields.get('qth', ''), 120),
        'gridsquare': _optional_code(fields.get('gridsquare', '').upper(), 20),
        'comment': _description(fields.get('comment', fields.get('notes', '')), 255),
    }


def export(rows):
    out = ['ADIF export from QuendAward Plus', '<adif_ver:5>3.1.4', '<eoh>']
    for row in rows:
        values = [('operator',row.operator.username),('station_callsign',row.award.name),('call',row.call),('band',row.band),('mode',row.mode),('qso_date',row.qso_date.strftime('%Y%m%d')),('time_on',row.time_on.strftime('%H%M%S'))]
        values += [('freq',row.frequency),('rst_sent',row.rst_sent),('rst_rcvd',row.rst_rcvd),('name',row.name),('qth',row.qth),('gridsquare',row.gridsquare),('comment',row.comment)]
        out.append(''.join(f'<{k}:{len(str(v))}>{v}' for k,v in values if v not in (None,'')) + '<eor>')
    return '\n'.join(out) + '\n'
