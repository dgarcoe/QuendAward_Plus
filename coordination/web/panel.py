"""Shared panel data for activity polling and DX Cluster form errors."""

from django.utils import timezone
import hashlib
import json

from ..award_access import can_manage, is_admin, visible_awards
from ..models import AwardImage
from ..reporting.domain import occupancy, radio_status
from ..reporting.django_adapter import active_slots, operator_metrics
from ..services import close_expired


def activity_snapshot(request, award):
    close_expired(award)
    rows = active_slots(award)
    now = timezone.now()
    for row in rows:
        row.sync_online, row.sync_khz = radio_status(now, award.sync_disabled, row.sync_seen_at, row.sync_hz)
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
    state = occupancy(rows, request.user.pk, award.operating, award.band_plan())
    return {
        **state, 'tab': 'activity', 'award': award,
        'metrics': operator_metrics(award, state['own_slot']),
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
