"""Access to special callsigns, independent of HTTP views."""

from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.utils import timezone

from .models import Award, Operator
from .reservations.domain import may_release


def active_user(user):
    return user.is_authenticated and user.is_active


def is_admin(user):
    return active_user(user) and (user.is_superuser or user.is_coordinator)


def can_release(user, reservation):
    return may_release(
        active=active_user(user),
        owner=user.pk == reservation.operator_id,
        administrator=is_admin(user),
    )


def can_manage(user, award):
    return active_user(user) and (is_admin(user) or award.managers.filter(pk=user.pk).exists())


def can_access(user, award):
    return active_user(user) and (
        not award.is_restricted
        or can_manage(user, award)
        or award.members.filter(pk=user.pk).exists()
    )


def require_access(user, award):
    if not can_access(user, award):
        raise PermissionDenied('No tienes acceso a este diploma.')


def eligible_operators(award):
    users = Operator.objects.filter(is_active=True)
    if award.is_restricted:
        users = users.filter(
            Q(member_awards=award)
            | Q(managed_awards=award)
            | Q(is_superuser=True)
            | Q(is_coordinator=True)
        ).distinct()
    return users


def visible_awards(user, include_closed=False):
    if not active_user(user):
        return Award.objects.none()
    awards = Award.objects.filter(is_active=True)
    if not is_admin(user):
        awards = awards.filter(
            Q(is_restricted=False) | Q(members=user) | Q(managers=user)
        ).distinct()
    if not include_closed:
        now = timezone.now()
        candidates = awards.only('start_date', 'end_date', 'time_zone', 'is_active', 'review_until')
        awards = awards.filter(pk__in=[a.pk for a in candidates if a.operating_at(now)])
    return awards.order_by('name')
