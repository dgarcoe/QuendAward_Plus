"""Aggregate only QSOs already scoped by the log's permissions and filters."""
import json
import re
from collections import Counter
from pathlib import Path

# bigcty snapshot from the same package as cty.json, see cty-license.txt.
CENTRES = json.loads(Path(__file__).with_name('cty-centres.json').read_text())
GRID = re.compile(r'[A-R]{2}[0-9]{2}(?:[A-X]{2}(?:[0-9]{2}(?:[A-X]{2})?)?)?')


def maidenhead(grid):
    """Latitude and longitude of the centre of a 4–10 character Maidenhead cell."""
    if not GRID.fullmatch(grid):
        return None
    x, y, step = -180, -90, 180
    for i, size in enumerate((18, 10, 24, 10, 24)):
        if i * 2 >= len(grid):
            break
        step /= size
        base = ord('0' if size == 10 else 'A')
        x += 2 * step * (ord(grid[i * 2]) - base)
        y += step * (ord(grid[i * 2 + 1]) - base)
    return round(y + step / 2, 6), round(x + step, 6)


class ContactMap:
    def __init__(self):
        self.points = Counter()
        self.missing = 0

    def add(self, grid, entity, count):
        grid = (grid or '').strip().upper()
        if GRID.fullmatch(grid):
            self.points[('grid', grid)] += count
        elif entity in CENTRES:
            self.points[('dxcc', entity)] += count
        else:
            self.missing += count

    def data(self):
        result = {'points': [], 'grid': 0, 'dxcc': 0, 'missing': self.missing}
        for (kind, label), count in self.points.most_common():
            lat, lon = maidenhead(label) if kind == 'grid' else CENTRES[label]
            result[kind] += count
            result['points'].append([lon, lat, count, kind, label])
        return result
