"""Django transaction boundary for reservations, history and notifications."""

from dataclasses import dataclass

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from ..award_access import can_release, require_access
from ..models import Award, Operator, Reservation
from . import application
from .domain import DisabledSlot, InactiveAward, OccupiedSlot, Slot


def activity_message(row, actor, verb):
    from ..chat import notify_room
    from ..models import ChatMessage

    text = f'{actor.username} ha {verb} {row.band} en {row.mode}'
    if actor.pk != row.operator_id:
        text += f' (reserva de {row.operator.username})'
    from ..telegram import queue_activity

    message = ChatMessage.objects.create(
        award_id=row.award_id,
        operator=actor,
        system=True,
        content=text + '.',
        activity={
            'name': actor.username,
            'reserved': verb == 'reservado',
            'band': row.band,
            'mode': row.mode,
            'owner': row.operator.username if actor.pk != row.operator_id else '',
        },
    )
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
            ended_at=ended_at or timezone.now(), released_by=actor
        ):
            activity_message(row, actor, 'liberado')


@dataclass(frozen=True)
class LockedReservations:
    operator: Operator
    award: Award

    def occupied(self, slot: Slot) -> bool:
        return Reservation.objects.filter(
            award=self.award, band=slot.band, mode=slot.mode, ended_at__isnull=True
        ).exists()

    @transaction.atomic
    def replace_current(self, slot: Slot) -> Reservation:
        now = timezone.now()
        close_active(
            Reservation.objects.filter(award=self.award, operator=self.operator),
            self.operator,
            ended_at=now,
        )
        try:
            row = Reservation.objects.create(
                award=self.award,
                operator=self.operator,
                band=slot.band,
                mode=slot.mode,
                started_at=now,
            )
        except IntegrityError as exc:
            # PostgreSQL names the partial unique indexes. Do not mask unrelated errors.
            constraint = getattr(getattr(exc.__cause__, 'diag', None), 'constraint_name', None)
            sqlite_unique = (
                getattr(exc.__cause__, 'sqlite_errorname', None) == 'SQLITE_CONSTRAINT_UNIQUE'
            )
            if not sqlite_unique and constraint not in (
                'one_active_reservation_per_slot',
                'one_active_reservation_per_operator_award',
            ):
                raise
            raise OccupiedSlot from exc
        activity_message(row, self.operator, 'reservado')
        return row


@transaction.atomic
def reserve(user, award_id, band, mode):
    # Both entry points acquire locks in the same order, operator then award.
    user = Operator.objects.select_for_update().get(pk=user.pk)
    award = Award.objects.select_for_update().get(pk=award_id)
    require_access(user, award)
    try:
        return application.reserve(
            LockedReservations(user, award),
            Slot(band, mode),
            operating=award.operating,
            plan=award.band_plan(),
        )
    except InactiveAward:
        raise ValidationError('El diploma está inactivo.') from None
    except DisabledSlot:
        raise ValidationError('Combinación de banda y modo no habilitada.') from None
    except OccupiedSlot:
        raise ValidationError('Esta banda y modo ya están ocupados.') from None


@transaction.atomic
def release(user, reservation_id):
    user = Operator.objects.select_for_update().get(pk=user.pk)
    row = Reservation.objects.get(pk=reservation_id)
    Award.objects.select_for_update().get(pk=row.award_id)
    if not can_release(user, row):
        raise PermissionDenied('No puedes liberar esta reserva.')
    # Conditional update is idempotent and keeps the original audit information.
    close_active(Reservation.objects.filter(pk=row.pk), user)


@transaction.atomic
def release_own(user):
    user = Operator.objects.select_for_update().get(pk=user.pk)
    close_active(Reservation.objects.filter(operator=user), user)


def close_expired(award):
    """Close at midnight in the activity time zone even if the worker woke up later."""
    from django.db.models.functions import Greatest

    if award.finished:
        cutoff = award.closing_time
        Reservation.objects.filter(award=award, ended_at__isnull=True).update(
            ended_at=Greatest('started_at', cutoff)
        )
