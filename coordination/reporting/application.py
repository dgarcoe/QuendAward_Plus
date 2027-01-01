"""Read use cases. Callers supply repositories already scoped to an authorized award."""

from datetime import datetime, timezone
from typing import Protocol

from .domain import reservation_rate


class ActivityReader(Protocol):
    def totals(self, day): ...
    def live(self, operator_id, band, mode, start): ...
    def summary(self): ...
    def completed(self): ...


class LogReader(Protocol):
    def statistics(self, column, descending): ...
    def revision(self): ...
    def contacts(self, ids): ...


def metrics(reader: ActivityReader, slot, now: datetime):
    now = now.astimezone(timezone.utc)
    if slot is None:
        return reader.totals(now.date())
    start = slot.started_at.astimezone(timezone.utc)
    count, last = reader.live(slot.operator_id, slot.band, slot.mode, start)
    return {'count': count, 'last': last, 'rate': reservation_rate(count, start, now)}


def award_summary(reader: ActivityReader, *, card_link, diploma_link):
    facts = dict(reader.summary())
    card = facts.pop('card')
    return {
        **facts, 'qsl_url': card_link(card) if card else '',
        'diploma_url': diploma_link() if facts['published'] else '',
    }


SORTS = {'date', 'call', 'band', 'mode', 'frequency', 'operator', 'origin'}


def log_report(reader: LogReader, *, contacts, sort, filtered, manager, username, activation_totals):
    if not contacts or sort.removeprefix('-') not in SORTS:
        sort = '-date'
    revision = reader.revision() if contacts else {}
    index, stats = reader.statistics(sort.removeprefix('-'), sort.startswith('-'))
    stats.update(sort=sort, log_revision=revision)
    if not contacts and index and not filtered:
        stats['activity_totals'] = activation_totals()
    export_count = 0
    if contacts:
        export_count = len(index) if manager else next(
            (row['count'] for row in stats['charts']['operators'] if row['operator'] == username), 0
        )
    return index, stats, export_count


def contact_page(reader: LogReader, entries):
    flags = dict(entries)
    rows = {row.pk: row for row in reader.contacts(flags)}
    for pk, row in rows.items():
        row.is_duplicate = flags[pk]
    return [rows[pk] for pk in flags if pk in rows]
