from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from .models import Award, Operator, Reservation, BAND_MODES


def is_admin(user):
    return user.is_authenticated and user.is_active and (user.is_superuser or user.is_coordinator)


def can_release(user, reservation):
    return user.is_authenticated and user.is_active and (user.pk == reservation.operator_id or is_admin(user))


def can_access(user, award):
    return user.is_authenticated and user.is_active and ((user.is_superuser or user.is_coordinator) or not award.is_restricted
        or award.members.filter(pk=user.pk).exists() or award.managers.filter(pk=user.pk).exists())


def can_manage(user, award):
    return user.is_authenticated and user.is_active and ((user.is_superuser or user.is_coordinator) or award.managers.filter(pk=user.pk).exists())


def require_access(user, award):
    if not can_access(user, award):
        raise PermissionDenied("No tienes acceso a este diploma.")


def activity_message(row, actor, verb):
    from .chat import notify_room
    from .models import ChatMessage
    text = f'{actor.username} ha {verb} {row.band} en {row.mode}'
    if actor.pk != row.operator_id:
        text += f' (reserva de {row.operator.username})'
    from .telegram import queue_activity
    message = ChatMessage.objects.create(award_id=row.award_id, operator=actor, system=True, content=text + '.',
        activity={'name': actor.username, 'reserved': verb == 'reservado', 'band': row.band,
                  'mode': row.mode, 'owner': row.operator.username if actor.pk != row.operator_id else ''})
    queue_activity(message)
    notify_room(row.award_id)


@transaction.atomic
def close_active(rows, actor, ended_at=None):
    for row in rows.filter(ended_at__isnull=True).order_by('award_id', 'pk'):
        award = Award.objects.select_for_update().get(pk=row.award_id)
        if award.finished:
            close_expired(award)
            continue
        if Reservation.objects.filter(pk=row.pk, ended_at__isnull=True).update(
                ended_at=ended_at or timezone.now(), released_by=actor):
            activity_message(row, actor, 'liberado')


@transaction.atomic
def reserve(user, award_id, band, mode):
    # Lock in the same order as release: operator then award.
    user = Operator.objects.select_for_update().get(pk=user.pk)
    award = Award.objects.select_for_update().get(pk=award_id)
    require_access(user, award)
    if award.finished or not award.is_active:
        raise ValidationError("El diploma está inactivo.")
    if not award.allows(band, mode) or mode not in BAND_MODES.get(band, []):
        raise ValidationError("Combinación de banda y modo no habilitada.")
    # Match the original: check the destination before releasing the old slot.
    if Reservation.objects.filter(award=award, band=band, mode=mode, ended_at__isnull=True).exists():
        raise ValidationError("Esta banda y modo ya están ocupados.")
    try:
        with transaction.atomic():
            now = timezone.now()
            close_active(Reservation.objects.filter(award=award, operator=user), user, ended_at=now)
            row = Reservation.objects.create(award=award, operator=user, band=band, mode=mode, started_at=now)
            activity_message(row, user, "reservado")
            return row
    except IntegrityError:
        raise ValidationError("Esta banda y modo ya están ocupados.") from None


@transaction.atomic
def release(user, reservation_id):
    user = Operator.objects.select_for_update().get(pk=user.pk)
    row = Reservation.objects.get(pk=reservation_id)
    award = Award.objects.select_for_update().get(pk=row.award_id)
    if not can_release(user, row):
        raise PermissionDenied("No puedes liberar esta reserva.")
    # Conditional update is idempotent and keeps the original audit information.
    close_active(Reservation.objects.filter(pk=row.pk), user)


@transaction.atomic
def release_own(user):
    user = Operator.objects.select_for_update().get(pk=user.pk)
    close_active(Reservation.objects.filter(operator=user), user)


def close_expired(award):
    """The logical end is UTC midnight even if the worker woke up later."""
    from datetime import datetime, timedelta, timezone as tz
    from django.db.models.functions import Greatest
    if award.finished:
        cutoff = datetime.combine(award.end_date + timedelta(days=1), datetime.min.time(), tz.utc)
        Reservation.objects.filter(award=award, ended_at__isnull=True).update(
            ended_at=Greatest('started_at', cutoff))


def can_change_log(user, award):
    return not award.finished or (award.reviewing and can_manage(user, award))


def require_log_change(user, award):
    if not can_change_log(user, award):
        raise PermissionDenied
