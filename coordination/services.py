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


@transaction.atomic
def reserve(user, award_id, band, mode):
    # Lock in the same order as release: operator then award.
    user = Operator.objects.select_for_update().get(pk=user.pk)
    award = Award.objects.select_for_update().get(pk=award_id)
    require_access(user, award)
    if not award.is_active:
        raise ValidationError("El diploma está inactivo.")
    if not award.allows(band, mode) or mode not in BAND_MODES.get(band, []):
        raise ValidationError("Combinación de banda y modo no habilitada.")
    # Match the original: check the destination before releasing the old slot.
    if Reservation.objects.filter(award=award, band=band, mode=mode, ended_at__isnull=True).exists():
        raise ValidationError("Esta banda y modo ya están ocupados.")
    try:
        with transaction.atomic():
            now = timezone.now()
            Reservation.objects.filter(award=award, operator=user, ended_at__isnull=True).update(
                ended_at=now, released_by=user)
            return Reservation.objects.create(award=award, operator=user, band=band, mode=mode, started_at=now)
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
    Reservation.objects.filter(pk=row.pk, ended_at__isnull=True).update(ended_at=timezone.now(), released_by=user)


@transaction.atomic
def release_own(user):
    user = Operator.objects.select_for_update().get(pk=user.pk)
    Reservation.objects.filter(operator=user, ended_at__isnull=True).update(ended_at=timezone.now(), released_by=user)
