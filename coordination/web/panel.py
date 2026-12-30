"""Shared panel data for activity polling and DX Cluster form errors."""

from datetime import timedelta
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
    return {
        'award': award,
        'reservations': rows,
        'own_slot': next((row for row in rows if row.operator_id == request.user.pk), None),
        'matrix': matrix,
        'modes': MODES,
        'tab': 'activity',
        'operator_count': len({row.operator_id for row in rows}),
        'band_count': len({row.band for row in rows}),
        'can_release_others': is_admin(request.user),
    }


def activity_context(request, award):
    rows, revision = activity_snapshot(request, award)
    return {
        **matrix_context(request, award, rows),
        'matrix_revision': revision,
        'awards': visible_awards(request.user, include_closed=True),
        'has_image': AwardImage.objects.filter(award=award).exists(),
        'can_manage': can_manage(request.user, award),
    }
