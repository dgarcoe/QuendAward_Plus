import re
import uuid
from datetime import date, time
from decimal import Decimal, InvalidOperation

MAX_ADIF_BYTES = 10 * 1024 * 1024
_BAND_RANGES = [(1.8,2.0,'160m'),(3.5,4.0,'80m'),(5.3,5.5,'60m'),(7.0,7.3,'40m'),(10.1,10.15,'30m'),(14.0,14.35,'20m'),(18.068,18.168,'17m'),(21,21.45,'15m'),(24.89,24.99,'12m'),(28,29.7,'10m'),(50,54,'6m'),(144,148,'2m'),(420,450,'70cm')]

def parse(text):
    if '<eoh>' in text.lower(): text = re.split(r'<eoh>', text, flags=re.I, maxsplit=1)[1]
    for raw in re.split(r'<eor\s*/?>', text, flags=re.I):
        fields = {}
        pos = 0
        while True:
            match = re.search(r'<([^:>]+):(\d+)(?::[^>]*)?>', raw[pos:], re.I)
            if not match: break
            start = pos + match.end(); length = int(match.group(2)); end = start + length
            if end > len(raw): break
            fields[match.group(1).lower()] = raw[start:end].strip(); pos = end
        call = fields.get('call','').upper()
        d, t = fields.get('qso_date',''), fields.get('time_on','')
        if not call or len(d) != 8 or not d.isdigit() or len(t) < 4 or not t[:4].isdigit(): continue
        band = fields.get('band','').lower()
        try: freq = Decimal(fields.get('freq','')) if fields.get('freq') else None
        except InvalidOperation: freq = None
        if not band and freq:
            band = next((b for lo,hi,b in _BAND_RANGES if lo <= float(freq) <= hi), '')
        mode = fields.get('submode') or fields.get('mode','')
        if not band or not mode: continue
        try:
            qso_date = date(int(d[:4]),int(d[4:6]),int(d[6:])); time_on = time(int(t[:2]),int(t[2:4]),int(t[4:6]) if len(t) >= 6 else 0)
        except ValueError:
            continue
        yield {'call': call, 'band': band, 'mode': mode.upper(), 'qso_date': qso_date, 'time_on': time_on, 'frequency': freq, 'rst_sent': fields.get('rst_sent',''), 'rst_rcvd': fields.get('rst_rcvd',''), 'name': fields.get('name',''), 'qth': fields.get('qth',''), 'gridsquare': fields.get('gridsquare','').upper(), 'comment': fields.get('comment', fields.get('notes','')), 'batch_id': uuid.uuid4()}

def export(rows):
    out = ['ADIF export from QuendAward Plus', '<adif_ver:5>3.1.4', '<eoh>']
    for row in rows:
        values = [('operator',row.operator.username),('station_callsign',row.award.name),('call',row.call),('band',row.band),('mode',row.mode),('qso_date',row.qso_date.strftime('%Y%m%d')),('time_on',row.time_on.strftime('%H%M%S'))]
        values += [('freq',row.frequency),('rst_sent',row.rst_sent),('rst_rcvd',row.rst_rcvd),('name',row.name),('qth',row.qth),('gridsquare',row.gridsquare),('comment',row.comment)]
        out.append(''.join(f'<{k}:{len(str(v))}>{v}' for k,v in values if v not in (None,'')) + '<eor>')
    return '\n'.join(out) + '\n'
