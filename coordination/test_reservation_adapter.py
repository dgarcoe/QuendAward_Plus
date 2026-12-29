from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import TestCase

from .models import Award, ChatMessage, Operator, Reservation
from .services import reserve


class ReservationRollbackTests(TestCase):
    def test_failed_insert_restores_current_slot_and_notifications(self):
        user = Operator.objects.create_user(username='EA1TEST')
        award = Award.objects.create(name='EG1TEST')
        original = reserve(user, award.pk, '20m', 'SSB')
        with patch.object(Reservation.objects, 'create', side_effect=RuntimeError('insert failed')):
            with self.assertRaisesRegex(RuntimeError, 'insert failed'):
                reserve(user, award.pk, '40m', 'CW')
        original.refresh_from_db()
        self.assertIsNone(original.ended_at)
        self.assertIsNone(original.released_by_id)
        self.assertEqual(Reservation.objects.get(award=award), original)
        self.assertTrue(ChatMessage.objects.get(award=award).activity['reserved'])

    def test_database_rejects_conflict_even_after_stale_availability_check(self):
        award = Award.objects.create(name='EG1TEST')
        user = Operator.objects.create_user(username='EA1TEST')
        other = Operator.objects.create_user(username='EA2TEST')
        original = reserve(user, award.pk, '20m', 'SSB')
        reserve(other, award.pk, '40m', 'CW')
        with patch(
            'coordination.reservations.django_adapter.LockedReservations.occupied',
            return_value=False,
        ):
            with self.assertRaisesMessage(ValidationError, 'Esta banda y modo ya están ocupados.'):
                reserve(user, award.pk, '40m', 'CW')
        original.refresh_from_db()
        self.assertIsNone(original.ended_at)
        self.assertEqual(ChatMessage.objects.filter(award=award).count(), 2)
