"""SQL projections for activity and logbook reports."""

from django.db.models import Count, Max, Q, Sum
from django.utils import timezone

from ..models import Reservation
from ..qso_statistics import read_statistics
from .application import metrics
from .contacts import frequency_issue


def active_slots(award):
    return list(
        Reservation.objects.filter(award=award, ended_at__isnull=True)
        .select_related('operator')
        .only('pk', 'band', 'mode', 'started_at', 'operator__username', 'sync_seen_at', 'sync_hz')
        .order_by('pk')
    )


def directory_rows(awards, query):
    if query:
        awards = awards.filter(name__icontains=query)
    return awards.annotate(
        contacts_total=Count('qsos'), logged_operators=Count('qsos__operator', distinct=True)
    ).order_by('-end_date', 'name')


def operator_metrics(award, slot):
    return metrics(ActivityQueries(award), slot, timezone.now())


class ActivityQueries:
    def __init__(self, award):
        self.award = award

    def totals(self, day):
        return self.award.qsos.aggregate(total=Count('pk'), today=Count('pk', filter=Q(qso_date=day)))

    def live(self, operator_id, band, mode, start):
        rows = self.award.qsos.filter(
            operator_id=operator_id, band=band, mode=mode, created_at__gte=start, live_id__isnull=False,
        ).filter(Q(qso_date__gt=start.date()) |
                 Q(qso_date=start.date(), time_on__gte=start.time().replace(microsecond=0)))
        last = rows.order_by('-qso_date', '-time_on', '-pk').values('call', 'time_on', 'origin').first()
        return rows.count(), last

    def summary(self):
        award = self.award
        return {
            'card': award.qsl_cards.filter(starts=None, enabled=True).only('token', 'award').first(),
            'published': award.diplomas.filter(enabled=True).count(),
            'categories': award.diplomas.count(),
            'members': award.members.filter(is_active=True).count(),
            'totals': award.qsos.aggregate(contacts=Count('pk'), stations=Count('call', distinct=True),
                                           operators=Count('operator', distinct=True)),
        }

    def completed(self):
        return list(Reservation.objects.filter(award=self.award, ended_at__isnull=False)
                    .select_related('operator'))


def log_revision(award):
    return award.qsos.aggregate(count=Count('pk'), latest=Max('pk'))


def upload_totals(batches):
    """Count only completed uploads in the caller's authorized scope."""
    return batches.filter(job__isnull=True).aggregate(
        files=Count('pk'), imported=Sum('inserted', default=0),
        skipped=Sum('duplicates', default=0), invalid=Sum('invalid', default=0),
    )


class LogQueries:
    def __init__(self, award, rows):
        self.award, self.rows = award, rows

    def revision(self):
        return log_revision(self.award)

    def statistics(self, column, descending):
        fields = {'date': ('qso_date', 'time_on'), 'operator': ('operator__username',)}.get(column, (column,))
        sign = '-' if descending else ''
        return read_statistics(self.rows, [sign + field for field in (*fields, 'pk')])

    def contacts(self, ids):
        rows = self.award.qsos.filter(pk__in=ids).select_related('operator')
        for row in rows:
            row.frequency_issue = frequency_issue(row.band, row.frequency)
        return rows
