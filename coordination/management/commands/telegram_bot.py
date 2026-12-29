import logging
import time
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections, transaction
from django.utils import timezone, translation

from coordination.models import TelegramCursor, TelegramDelivery
from coordination.services import can_access
from coordination.telegram import command
from coordination.telegram_transport import BotError, request_bot

logger = logging.getLogger(__name__)


def api(method, **params):
    return request_bot(settings.TELEGRAM_BOT_TOKEN, method, **params)


def handle_update(update):
    with transaction.atomic():
        cursor, _ = TelegramCursor.objects.select_for_update().get_or_create(pk=1)
        if update['update_id'] < cursor.offset:
            return
        msg = update.get('message', {})
        chat = msg.get('chat', {})
        reply = None
        if (chat.get('type') == 'private' and chat.get('id') == msg.get('from', {}).get('id')
                and msg.get('text', '').startswith('/')):
            reply = command(chat['id'], msg['text'])
        callback = update.get('callback_query')
        if callback:
            from coordination.telegram_reservations import reservation_command
            chat = callback.get('message', {}).get('chat', {})
            if chat.get('type') == 'private' and chat.get('id') == callback.get('from', {}).get('id'):
                reply = reservation_command(chat['id'], '/callback', callback.get('data', ''))
        cursor.offset = update['update_id'] + 1
        cursor.save(update_fields=['offset'])
    if callback:
        try:
            api('answerCallbackQuery', callback_query_id=callback['id'])
        except BotError:
            logger.info('El botón de Telegram ya no admite acuse.')
    if isinstance(reply, dict):
        api('sendMessage', chat_id=chat['id'], **reply)
    elif reply:
        for start in range(0, len(reply), 4000):
            api('sendMessage', chat_id=chat['id'], text=reply[start:start + 4000])


def deliver():
    rows = TelegramDelivery.objects.select_related('account__operator', 'message__award').filter(
        retry_at__lte=timezone.now()).order_by('pk')[:25]
    for row in rows:
        account = row.account
        award = row.message.award
        if (account.notifications and account.chat_id == row.chat_id and award and award.is_active
                and award.pk == account.award_id and can_access(account.operator, award)):
            try:
                with translation.override(account.operator.language):
                    api('sendMessage', chat_id=row.chat_id, text=f'{award.name} · {row.message.localized_content}')
            except BotError as exc:
                if exc.status == 403:
                    type(account).objects.filter(pk=account.pk, chat_id=row.chat_id).update(notifications=False)
                elif exc.status != 400:
                    row.retry_at = timezone.now() + timedelta(seconds=exc.delay)
                    row.save(update_fields=['retry_at'])
                    if exc.status == 429:
                        raise
                    continue
        row.delete()


class Command(BaseCommand):
    help = 'Recibe comandos privados y entrega avisos de actividad por Telegram.'

    def handle(self, *args, **options):
        if not settings.TELEGRAM_BOT_TOKEN:
            raise CommandError('Configura TELEGRAM_BOT_TOKEN antes de iniciar el bot.')
        while True:
            close_old_connections()
            try:
                deliver()
                cursor, _ = TelegramCursor.objects.get_or_create(pk=1)
                updates = api('getUpdates', offset=cursor.offset, timeout=3, allowed_updates=['message', 'callback_query'])
                for update in updates:
                    handle_update(update)
            except BotError as exc:
                logger.warning('Telegram no disponible (estado %s). Reintento en %s s.', exc.status, exc.delay)
                time.sleep(exc.delay)
