import json
import logging
import time
from datetime import timedelta
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections, transaction
from django.utils import timezone

from coordination.models import TelegramCursor, TelegramDelivery
from coordination.services import can_access
from coordination.telegram import command

logger = logging.getLogger(__name__)


class BotError(Exception):
    def __init__(self, status, delay=10):
        self.status = status
        self.delay = delay


def api(method, **params):
    request = Request(f'https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/{method}',
                      data=json.dumps(params).encode(), headers={'Content-Type': 'application/json'})
    try:
        with urlopen(request, timeout=15) as response:
            result = json.load(response)
    except HTTPError as exc:
        try:
            delay = json.load(exc).get('parameters', {}).get('retry_after', 10)
        except (ValueError, AttributeError):
            delay = 10
        raise BotError(exc.code, delay) from None
    except (TimeoutError, URLError, OSError, ValueError):
        raise BotError(0) from None
    if not result.get('ok'):
        raise BotError(result.get('error_code', 0))
    return result['result']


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
        cursor.offset = update['update_id'] + 1
        cursor.save(update_fields=['offset'])
    if reply:
        api('sendMessage', chat_id=chat['id'], text=reply[:4096])


def deliver():
    rows = TelegramDelivery.objects.select_related('account__operator', 'message__award').filter(
        retry_at__lte=timezone.now()).order_by('pk')[:25]
    for row in rows:
        account = row.account
        award = row.message.award
        if (account.notifications and account.chat_id == row.chat_id and award and award.is_active
                and award.pk == account.award_id and can_access(account.operator, award)):
            try:
                api('sendMessage', chat_id=row.chat_id, text=f'{award.name} · {row.message.content}')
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
                updates = api('getUpdates', offset=cursor.offset, timeout=3, allowed_updates=['message'])
                for update in updates:
                    handle_update(update)
            except BotError as exc:
                logger.warning('Telegram no disponible (estado %s). Reintento en %s s.', exc.status, exc.delay)
                time.sleep(exc.delay)
