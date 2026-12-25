"""Stable imports for callers using the original Django views module."""

from .web.accounts import OperatorLoginView, logout_view, settings_view
from .web.activity import activity_state, award_detail, dashboard, statistics
from .web.awards import award_image, award_review, manage_awards
from .web.logbook import qso_batch_delete, qso_clear, qso_export, qso_log, qso_progress
from .web.panel import activity_context
from .web.reservations import release_view, reserve_view

__all__ = [
    'OperatorLoginView',
    'activity_context',
    'activity_state',
    'award_detail',
    'award_image',
    'award_review',
    'dashboard',
    'logout_view',
    'manage_awards',
    'qso_batch_delete',
    'qso_clear',
    'qso_export',
    'qso_log',
    'qso_progress',
    'release_view',
    'reserve_view',
    'settings_view',
    'statistics',
]
