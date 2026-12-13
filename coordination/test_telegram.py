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
