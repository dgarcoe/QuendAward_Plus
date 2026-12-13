from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .management.commands.telegram_bot import deliver, handle_update
from .models import Award, Operator, TelegramAccount, TelegramDelivery
from .services import reserve
from .telegram import command


@override_settings(TELEGRAM_BOT_TOKEN='test-token')
class TelegramTests(TestCase):
    def setUp(self):
        self.user = Operator.objects.create_user(username='EA1RFI')
        self.actor = Operator.objects.create_user(username='EA1ABC')
        self.award = Award.objects.create(name='EG1TEST')
        self.client.force_login(self.user)

    def code(self):
        response = self.client.post(reverse('telegram-config'), {'action': 'link'})
        return response.context['code']

    def test_expiry_private_link_and_single_use(self):
        expired = self.code()
        TelegramAccount.objects.update(expires=timezone.now()-timedelta(seconds=1))
        self.assertIn('caducado', command(10, '/link '+expired))
        code = self.code()
        update = {'update_id': 3, 'message': {'chat': {'type': 'group', 'id': 10},
                  'from': {'id': 10}, 'text': '/start '+code}}
        with patch('coordination.management.commands.telegram_bot.api') as api:
            handle_update(update)
            api.assert_not_called()
            self.assertIsNone(TelegramAccount.objects.get().chat_id)
            update['update_id'] = 4
            update['message']['chat']['type'] = 'private'
            handle_update(update)
            handle_update(update)
            api.assert_called_once()
        self.assertEqual(TelegramAccount.objects.get().chat_id, 10)
        self.assertIn('caducado', command(11, '/link '+code))

    def test_delivery_and_revocation(self):
        command(10, '/link '+self.code())
        self.client.post(reverse('telegram-config'), {'action': 'preferences', 'award': self.award.pk, 'notifications': 'on'})
        reserve(self.actor, self.award.pk, '20m', 'SSB')
        with patch('coordination.management.commands.telegram_bot.api') as api:
            deliver()
            api.assert_called_once()
            self.assertIn('20m', api.call_args.kwargs['text'])
            api.reset_mock()
            reserve(self.actor, self.award.pk, '40m', 'CW')
            self.assertTrue(TelegramDelivery.objects.exists())
            self.award.is_restricted = True
            self.award.save()
            deliver()
            api.assert_not_called()
        self.assertFalse(TelegramDelivery.objects.exists())
        self.assertNotIn(self.award.name, command(10, '/awards'))
        command(10, '/unlink')
        self.assertFalse(TelegramAccount.objects.exists())

    def test_reserve_switch_cancel_and_stale_buttons(self):
        from .models import Reservation
        from .telegram_reservations import reservation_command
        command(10, '/link '+self.code())
        command(10, '/setaward EG1TEST')

        def click(reply, label):
            buttons = reply['reply_markup']['inline_keyboard']
            data = next(b['callback_data'] for group in buttons for b in group if b['text'] == label)
            return reservation_command(10, '/callback', data)

        bands = command(10, '/block')
        modes = click(bands, '20m')
        confirm = click(modes, 'SSB')
        self.assertFalse(Reservation.objects.exists())
        self.assertIn('confirmada', click(confirm, 'Confirmar reserva'))
        self.assertIn('vigente', click(confirm, 'Confirmar reserva'))
        self.assertIn('EA1RFI', command(10, '/blocks'))
        self.assertIn('20m', command(10, '/myblocks'))
        change = command(10, '/block 40m CW')
        self.assertIn('Se liberará', change['text'])
        self.assertIn('cancelada', click(change, 'Cancelar'))
        release_prompt = command(10, '/unblock')
        reserve(self.user, self.award.pk, '40m', 'CW')
        self.assertIn('ya no', click(release_prompt, 'Confirmar liberación'))
        self.assertIn('Liberada', click(command(10, '/unblock'), 'Confirmar liberación'))

    def test_permissions_are_rechecked_before_confirming(self):
        from .models import Reservation
        command(10, '/link '+self.code())
        command(10, '/setaward EG1TEST')
        reserve(self.actor, self.award.pk, '20m', 'SSB')
        self.assertIsInstance(command(10, '/unblock 20m SSB'), str)
        prompt = command(10, '/block 40m CW')
        data = prompt['reply_markup']['inline_keyboard'][0][0]['callback_data']
        self.award.is_restricted = True
        self.award.save()
        callback = {'id': 'example', 'message': {'chat': {'type': 'private', 'id': 10}},
                    'from': {'id': 10}, 'data': data}
        with patch('coordination.management.commands.telegram_bot.api') as api:
            handle_update({'update_id': 9, 'callback_query': callback})
            self.assertIn('accesible', api.call_args.kwargs['text'])
        self.assertFalse(Reservation.objects.filter(operator=self.user).exists())
