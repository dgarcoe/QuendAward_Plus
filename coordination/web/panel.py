"""Shared panel data for activity polling and DX Cluster form errors."""

from datetime import timedelta, timezone as utc_zone
from django.db.models import Count, Q
from django.utils import timezone
import hashlib
import json

from ..award_access import can_manage, is_admin, visible_awards
from ..models import BANDS, MODES, AwardImage, Reservation
from ..services import close_expired


def activity_snapshot(request, award):
    close_expired(award)
    rows = list(
        Reservation.objects.filter(award=award, ended_at__isnull=True)
        .select_related('operator')
        .only('pk', 'band', 'mode', 'started_at', 'operator__username', 'sync_seen_at', 'sync_hz')
        .order_by('pk')
    )
    cutoff = timezone.now() - timedelta(seconds=55)
    for row in rows:
        row.sync_online = bool(not award.sync_disabled and row.sync_seen_at and row.sync_seen_at >= cutoff)
        row.sync_khz = f"{row.sync_hz / 1000:.2f}" if row.sync_online and row.sync_hz else ""
    signature = [
        request.LANGUAGE_CODE,
        request.user.pk,
        award.pk,
        award.name,
        award.is_active,
        award.sync_disabled,
        award.finished,
        award.scheduled,
        str(award.start_date),
        str(award.end_date),
        award.time_zone,
        award.allowed_bands,
        award.allowed_modes,
        award.allowed_slots,
        is_admin(request.user),
        [
            (
                row.pk,
                row.band,
                row.mode,
                row.operator_id,
                row.operator.username,
                row.sync_online, row.sync_khz,
                row.started_at.isoformat(),
            )
            for row in rows
        ],
    ]
    revision = hashlib.sha256(json.dumps(signature).encode()).hexdigest()
    return rows, revision


def matrix_context(request, award, rows):
    slots = {(row.band, row.mode): row for row in rows}
    operating = award.operating
    plan = award.band_plan()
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
    own = next((row for row in rows if row.operator_id == request.user.pk), None)
    return {
        'metrics': operator_metrics(award, own),
        'award': award,
        'reservations': rows,
        'own_slot': own,
        'free_count': sum(cell['enabled'] and cell['reservation'] is None
                          for row in matrix for cell in row['cells']),
        'matrix': matrix,
        'modes': MODES,
        'tab': 'activity',
        'operator_count': len({row.operator_id for row in rows}),
        'band_count': len({row.band for row in rows}),
        'can_release_others': is_admin(request.user),
    }


def operator_metrics(award, slot):
    now = timezone.now().astimezone(utc_zone.utc)
    if not slot:
        return award.qsos.aggregate(total=Count('pk'), today=Count('pk', filter=Q(qso_date=now.date())))
    start = slot.started_at.astimezone(utc_zone.utc)
    contacts = award.qsos.filter(
        operator_id=slot.operator_id, band=slot.band, mode=slot.mode,
        created_at__gte=start, live_id__isnull=False,
    ).filter(Q(qso_date__gt=start.date()) |
             Q(qso_date=start.date(), time_on__gte=start.time().replace(microsecond=0)))
    last = contacts.order_by('-qso_date', '-time_on', '-pk').values('call', 'time_on', 'origin').first()
    count = contacts.count()
    seconds = (now - start).total_seconds()
    return {'count': count, 'last': last, 'rate': round(count * 3600 / seconds, 1) if seconds >= 60 else None}


def activity_context(request, award):
    rows, revision = activity_snapshot(request, award)
    return {
        **matrix_context(request, award, rows),
        'matrix_revision': revision,
        'awards': visible_awards(request.user, include_closed=True),
        'has_image': AwardImage.objects.filter(award=award).exists(),
        'can_manage': can_manage(request.user, award),
    }
