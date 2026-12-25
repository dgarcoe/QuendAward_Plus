import hashlib
import secrets
from datetime import timedelta

from django.utils.translation import gettext as tr, override
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .models import TelegramAccount, TelegramDelivery
from .services import can_access
from .award_access import visible_awards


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
        messages.success(request, tr('Cuenta de Telegram desvinculada.'))
    elif action == 'preferences':
        award_id = request.POST.get('award')
        account.award = get_object_or_404(visible_awards(request.user), pk=award_id) if award_id and award_id.isdecimal() and len(award_id) <= 18 else None
        account.notifications = bool(account.award and request.POST.get('notifications'))
        account.save()
        account.telegramdelivery_set.all().delete()
        messages.success(request, tr('Preferencias de Telegram guardadas.'))
    elif action == 'link' and account.chat_id is None:
        code = secrets.token_urlsafe(24)
        account.code_hash = digest(code)
        account.expires = timezone.now() + timedelta(minutes=10)
        account.save()
        return render(request, 'coordination/telegram_link.html', {
            'code': code, 'bot': settings.TELEGRAM_BOT_USERNAME, 'tab': 'settings'})
    return redirect(reverse('settings') + '#telegram')


def command(chat_id, text):
    linked = TelegramAccount.objects.filter(chat_id=chat_id)
    _word, _, arg = text.strip().partition(' ')
    if _word.split('@')[0].lower() in ('/link', '/start') and arg:
        linked = TelegramAccount.objects.filter(code_hash=digest(arg.strip()), expires__gt=timezone.now())
    language = linked.values_list('operator__language', flat=True).first() or 'es'
    with override(language):
        return _command(chat_id, text)


def _command(chat_id, text):
    word, _, arg = text.strip().partition(' ')
    word = word.split('@')[0].lower()
    if word in ('/start', '/link') and arg:
        with transaction.atomic():
            account = TelegramAccount.objects.select_for_update().filter(
                code_hash=digest(arg.strip()), expires__gt=timezone.now(),
                operator__is_active=True, chat_id__isnull=True).first()
            if account is None:
                return tr('Código caducado o incorrecto. Genera otro en Configuración.')
            try:
                with transaction.atomic():
                    account.chat_id = chat_id
                    account.code_hash = ''
                    account.expires = None
                    account.save()
            except IntegrityError:
                return tr('Esta cuenta de Telegram ya está vinculada.')
            return tr('Vinculación completada para %(operator)s. Elige tus avisos en Configuración.') % {'operator': account.operator.username}
    account = TelegramAccount.objects.select_related('operator', 'award').filter(
        chat_id=chat_id, operator__is_active=True).first()
    if account is None:
        return tr('Abre Configuración → Telegram en QuendAward para vincular tu cuenta.')
    if word == '/lang':
        language = arg.strip().lower()
        if language not in dict(settings.LANGUAGES):
            return tr('Selecciona un idioma: /lang es, /lang gl, /lang en.')
        account.operator.language = language
        account.operator.save(update_fields=['language'])
        with override(language):
            return tr('Idioma actualizado.')
    if word in ('/blocks', '/myblocks', '/block', '/unblock'):
        from .telegram_reservations import reservation_command
        return reservation_command(chat_id, word, arg)
    if word == '/unlink':
        account.delete()
        return tr('Cuenta desvinculada.')
    if word == '/awards':
        return tr('Indicativos disponibles: ') + (', '.join(visible_awards(account.operator).values_list('name', flat=True)) or tr('ninguno'))
    if word == '/setaward':
        award = visible_awards(account.operator).filter(name__iexact=arg.strip()).first()
        if not award:
            return tr('Usa /awards para consultar los indicativos disponibles.')
        account.award = award
        account.save(update_fields=['award'])
        return tr('Indicativo seleccionado: %(award)s.') % {'award': award.name}
    allowed = account.award and account.award.operating and can_access(account.operator, account.award)
    if word == '/notifications' and arg in ('on', 'off'):
        if arg == 'on' and not allowed:
            return tr('Selecciona primero un indicativo con /setaward.')
        account.notifications = arg == 'on'
        account.save(update_fields=['notifications'])
        return tr('Avisos activados.') if account.notifications else tr('Avisos desactivados.')
    if word == '/status':
        name = account.award.name if allowed else tr('Sin indicativo')
        status = tr('activos') if allowed and account.notifications else tr('desactivados')
        return f"{account.operator.username} · {name} · {tr('Avisos')} {status}"
    return tr('Comandos: ') + '/blocks, /myblocks, /block, /unblock, /status, /awards, /setaward, /notifications on|off, /lang es|gl|en, /unlink.' 


def queue_activity(message):
    accounts = TelegramAccount.objects.filter(award_id=message.award_id, notifications=True,
        operator__is_active=True, chat_id__isnull=False).exclude(operator_id=message.operator_id)
    TelegramDelivery.objects.bulk_create([
        TelegramDelivery(account_id=pk, chat_id=chat_id, message=message)
        for pk, chat_id in accounts.values_list('pk', 'chat_id')
    ])
