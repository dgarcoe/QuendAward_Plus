"""Shared panel data for activity polling and DX Cluster form errors."""

from ..award_access import can_manage, is_admin, visible_awards
from ..models import BANDS, MODES, AwardImage, Reservation
from ..services import close_expired


def activity_context(request, award):
    close_expired(award)
    rows = list(
        Reservation.objects.filter(award=award, ended_at__isnull=True).select_related('operator')
    )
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
        'awards': visible_awards(request.user, include_closed=True),
        'reservations': rows,
        'own_slot': next((row for row in rows if row.operator_id == request.user.pk), None),
        'matrix': matrix,
        'modes': MODES,
        'tab': 'activity',
        'operator_count': len({row.operator_id for row in rows}),
        'band_count': len({row.band for row in rows}),
        'has_image': AwardImage.objects.filter(award=award).exists(),
        'can_release_others': is_admin(request.user),
        'can_manage': can_manage(request.user, award),
    }
