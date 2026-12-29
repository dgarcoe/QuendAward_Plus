"""Read one resumable ADIF block and account for the storage result."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from itertools import islice

from ..adif import records

END = re.compile(rb'<eor\s*/?>', re.I)
HEADER = re.compile(rb'<eoh>', re.I)
BLOCK_SIZE = 500


@dataclass(frozen=True)
class Progress:
    offset: int
    parsed: int
    inserted: int
    duplicates: int
    invalid: int


def import_block(
    payload: bytes,
    offset: int,
    store: Callable[[list[dict]], int],
    *,
    limit: int | None = BLOCK_SIZE,
) -> Progress:
    """Store valid contacts and return deltas. Only advance after a successful write."""
    if offset == 0 and (header := HEADER.search(payload)):
        offset = header.end()
    count = 0
    end = offset
    for marker in islice(END.finditer(payload, offset), limit):
        count += 1
        end = marker.end()
    if count != limit:
        end = len(payload)
    rows = list(records(payload[offset:end].decode('utf-8', errors='replace')))
    inserted = store(rows)
    return Progress(end, count, inserted, len(rows) - inserted, max(0, count - len(rows)))
