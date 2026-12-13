import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .models import TelegramAccount, TelegramDelivery
from .services import can_access
from .views import visible_awards


def digest(code):
    return hashlib.sha256(code.encode()).hexdigest()


@login_required
@never_cache
@require_POST
@transaction.atomic
def configure(request):
    if not settings.TELEGRAM_BOT_TOKEN:
        return redirect('settings')
    account, _ = TelegramAccount.objects.select_for_update().get_or_create(operator=request.user)
    action = request.POST.get('action')
    if action == 'unlink':
        account.delete()
        messages.success(request, 'Cuenta de Telegram desvinculada.')
    elif action == 'preferences':
        award_id = request.POST.get('award')
        account.award = get_object_or_404(visible_awards(request.user), pk=award_id) if award_id and award_id.isdecimal() and len(award_id) <= 18 else None
        account.notifications = bool(account.award and request.POST.get('notifications'))
        account.save()
        account.telegramdelivery_set.all().delete()
        messages.success(request, 'Preferencias de Telegram guardadas.')
    elif action == 'link' and account.chat_id is None:
        code = secrets.token_urlsafe(24)
        account.code_hash = digest(code)
        account.expires = timezone.now() + timedelta(minutes=10)
        account.save()
        return render(request, 'coordination/telegram_link.html', {
            'code': code, 'bot': settings.TELEGRAM_BOT_USERNAME, 'tab': 'settings'})
    return redirect('settings')


def command(chat_id, text):
    word, _, arg = text.strip().partition(' ')
    word = word.split('@')[0].lower()
    if word in ('/start', '/link') and arg:
        with transaction.atomic():
            account = TelegramAccount.objects.select_for_update().filter(
                code_hash=digest(arg.strip()), expires__gt=timezone.now(),
                operator__is_active=True, chat_id__isnull=True).first()
            if account is None:
                return 'Código caducado o incorrecto. Genera otro en Configuración.'
            try:
                with transaction.atomic():
                    account.chat_id = chat_id
                    account.code_hash = ''
                    account.expires = None
                    account.save()
            except IntegrityError:
                return 'Esta cuenta de Telegram ya está vinculada.'
            return f'Vinculación completada para {account.operator.username}. Elige tus avisos en Configuración.'
    account = TelegramAccount.objects.select_related('operator', 'award').filter(
        chat_id=chat_id, operator__is_active=True).first()
    if account is None:
        return 'Abre Configuración → Telegram en QuendAward para vincular tu cuenta.'
    if word in ('/blocks', '/myblocks', '/block', '/unblock'):
        from .telegram_reservations import reservation_command
        return reservation_command(chat_id, word, arg)
    if word == '/unlink':
        account.delete()
        return 'Cuenta desvinculada.'
    if word == '/awards':
        return 'Indicativos disponibles: ' + (', '.join(visible_awards(account.operator).values_list('name', flat=True)) or 'ninguno')
    if word == '/setaward':
        award = visible_awards(account.operator).filter(name__iexact=arg.strip()).first()
        if not award:
            return 'Usa /awards para consultar los indicativos disponibles.'
        account.award = award
        account.save(update_fields=['award'])
        return f'Indicativo seleccionado: {award.name}.'
    allowed = account.award and account.award.is_active and can_access(account.operator, account.award)
    if word == '/notifications' and arg in ('on', 'off'):
        if arg == 'on' and not allowed:
            return 'Selecciona primero un indicativo con /setaward.'
        account.notifications = arg == 'on'
        account.save(update_fields=['notifications'])
        return 'Avisos activados.' if account.notifications else 'Avisos desactivados.'
    if word == '/status':
        return f'{account.operator.username} · {account.award.name if allowed else "Sin indicativo"} · Avisos {"activos" if allowed and account.notifications else "desactivados"}'
    return 'Comandos: /blocks, /myblocks, /block, /unblock, /status, /awards, /setaward INDICATIVO, /notifications on, /notifications off, /unlink.'


def queue_activity(message):
    accounts = TelegramAccount.objects.filter(award_id=message.award_id, notifications=True,
        operator__is_active=True, chat_id__isnull=False).exclude(operator_id=message.operator_id)
    TelegramDelivery.objects.bulk_create([
        TelegramDelivery(account_id=pk, chat_id=chat_id, message=message)
        for pk, chat_id in accounts.values_list('pk', 'chat_id')
    ])
