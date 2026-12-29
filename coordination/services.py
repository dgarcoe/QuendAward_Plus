"""Compatibility imports for existing callers and logbook permissions."""

from django.core.exceptions import PermissionDenied

from .award_access import (
    can_access as can_access,
    can_manage as can_manage,
    can_release as can_release,
    is_admin as is_admin,
    require_access as require_access,
)
from .reservations.django_adapter import (
    activity_message as activity_message,
    close_active as close_active,
    close_expired as close_expired,
    release as release,
    release_own as release_own,
    reserve as reserve,
)


def can_change_log(user, award):
    state = award.state
    return not state.log_locked and (not state.reviewing or can_manage(user, award))


def require_log_change(user, award):
    if not can_change_log(user, award):
        raise PermissionDenied
