"""Offline DXCC lookup using the bundled CTY snapshot (see cty-license.txt)."""
from functools import lru_cache
import json
from pathlib import Path
import re


def _load():
    prefixes, exact = {}, {}
    for entity, entries in json.loads(Path(__file__).with_name('cty.json').read_text()).items():
        for entry in entries.split():
            if entry.startswith('='):
                exact[entry[1:]] = entity
            else:
                prefixes[entry] = entity
    return prefixes, exact


PREFIXES, EXACT = _load()
UNKNOWN = 'Other / unknown'


@lru_cache(maxsize=16384)
def resolve(callsign):
    call = (callsign or '').strip().upper()
    parts = call.split('/')
    while len(parts) > 1 and (parts[-1] in {'P', 'M', 'QRP', 'QRPP', 'A'} or parts[-1].isdigit()):
        parts.pop()
    base = parts[0]
    if len(parts) == 2 and len(parts[1]) < len(base):
        base = parts[1]
    match = re.match(r'^[A-Z0-9]*[0-9]', base)
    label = match.group() if match else base[:3] or '?'
    if call.endswith(('/MM', '/AM')):
        return UNKNOWN, label
    entity = EXACT.get(call) or EXACT.get('/'.join(parts)) or EXACT.get(base)
    if not entity:
        entity = next((PREFIXES[base[:i]] for i in range(len(base), 0, -1)
                       if base[:i] in PREFIXES), UNKNOWN)
    return entity, label
