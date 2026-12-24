"""Private Telegram conversation for reservations on the selected award."""
import secrets
from datetime import timedelta

from django.utils.translation import gettext as tr, override
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from .models import Award, BAND_MODES, Operator, Reservation, TelegramAccount
from .services import can_access, can_release, release, reserve


def choices(text, nonce, options, columns=3):
    buttons = [{'text': label, 'callback_data': f'{nonce} {value}'} for label, value in options]
    rows = [buttons[i:i + columns] for i in range(0, len(buttons), columns)]
    rows.append([{'text': tr('Cancelar'), 'callback_data': f'{nonce} cancel'}])
    return {'text': text, 'reply_markup': {'inline_keyboard': rows}}


def save_step(account, stage, **details):
    nonce = secrets.token_hex(8)
    account.pending = {'nonce': nonce, 'stage': stage, 'award': account.award_id,
                       'until': (timezone.now() + timedelta(minutes=5)).timestamp(), **details}
    account.save(update_fields=['pending'])
    return nonce


def clear_step(account):
    account.pending = {}
    account.save(update_fields=['pending'])


@transaction.atomic
def reservation_command(chat_id, word, arg=''):
    language = TelegramAccount.objects.filter(chat_id=chat_id).values_list('operator__language', flat=True).first()
    with override(language or 'es'):
        return _reservation_command(chat_id, word, arg)


def _reservation_command(chat_id, word, arg):
    account = TelegramAccount.objects.select_for_update(no_key=True).filter(chat_id=chat_id).first()
    if not account:
        return tr('Vincula tu cuenta desde Configuración.')
    user = Operator.objects.select_for_update().get(pk=account.operator_id)
    award = Award.objects.select_for_update().filter(pk=account.award_id, is_active=True).first()
    if not award or not award.operating or not can_access(user, award):
        return tr('Selecciona un indicativo activo y accesible con /setaward.')
    rows = Reservation.objects.filter(award=award, ended_at__isnull=True)
    mine = rows.filter(operator=user).first()
    if word in ('/blocks', '/myblocks'):
        listing = rows.filter(operator=user) if word == '/myblocks' else rows
        lines = [f'{r.band} · {r.mode} — {r.operator.username}' for r in listing.select_related('operator')]
        return award.name + '\n' + ('\n'.join(lines) or tr('Sin reservas activas.'))

    plan = {band: [mode for mode in modes if award.allows(band, mode)]
            for band, modes in BAND_MODES.items()}
    select_band = None
    if word == '/callback':
        nonce, _, value = arg.partition(' ')
        step = account.pending
        if (not step or step['nonce'] != nonce or step['award'] != award.pk
                or step['until'] < timezone.now().timestamp()):
            return tr('Esta selección ya no está vigente. Inicia de nuevo la operación.')
        clear_step(account)
        if value == 'cancel':
            return tr('Operación cancelada.')
        if step['stage'] == 'band':
            select_band = value
        elif step['stage'] == 'mode':
            word, arg = '/block', f"{step['band']} {value}"
        elif value == 'yes' and step['stage'] in ('reserve', 'release'):
            try:
                if step['stage'] == 'reserve':
                    if (mine.pk if mine else None) != step['previous']:
                        return tr('Tu reserva ha cambiado. Consulta /myblocks y vuelve a confirmar.')
                    row = reserve(user, award.pk, step['band'], step['mode'])
                    return tr('%(award)s · Reserva confirmada: %(band)s %(mode)s.') % {'award': award.name, 'band': row.band, 'mode': row.mode}
                row = rows.filter(pk=step['row']).first()
                if not row or not can_release(user, row):
                    return tr('La reserva ya no está disponible para liberar.')
                release(user, row.pk)
                return tr('%(award)s · Liberada: %(band)s %(mode)s.') % {'award': award.name, 'band': row.band, 'mode': row.mode}
            except ValidationError as exc:
                return ' '.join(tr(msg) for msg in exc.messages)
            except PermissionDenied:
                return tr('La operación ya no está permitida.')
        else:
            return tr('Selección no válida.')
    if select_band is not None:
        modes = plan.get(select_band, [])
        if not modes:
            return tr('Banda no habilitada.')
        nonce = save_step(account, 'mode', band=select_band)
        return choices(tr('%(award)s · %(band)s: selecciona modo.') % {'award': award.name, 'band': select_band}, nonce, [(m, m) for m in modes])
    args = arg.split()
    if word == '/block' and not args:
        bands = [(b, b) for b in plan if plan[b]]
        if not bands:
            return tr('Este indicativo no tiene combinaciones habilitadas.')
        return choices(tr('%(award)s · Selecciona banda.') % {'award': award.name}, save_step(account, 'band'), bands, 5)
    if word == '/unblock' and not args:
        row = mine
    else:
        if len(args) != 2:
            return tr('Uso: %(word)s BANDA MODO.') % {'word': word}
        band = next((b for b in plan if b.lower() == args[0].lower()), None)
        mode = args[1].upper()
        row = rows.filter(band=band, mode=mode).first()
        if word == '/block':
            if mode not in plan.get(band, []):
                return tr('Combinación de banda y modo no habilitada.')
            if row:
                return tr('La combinación ya está ocupada.')
            nonce = save_step(account, 'reserve', band=band, mode=mode, previous=mine.pk if mine else None)
            question = tr('¿Reservar %(band)s %(mode)s en %(award)s?') % {'band': band, 'mode': mode, 'award': award.name}
            if mine:
                question += tr(' Se liberará tu reserva de %(band)s %(mode)s.') % {'band': mine.band, 'mode': mine.mode}
            return choices(question, nonce, [(tr('Confirmar reserva'), 'yes')])
    if not row or not can_release(user, row):
        return tr('No tienes una reserva que puedas liberar en esa combinación.')
    nonce = save_step(account, 'release', row=row.pk)
    return choices(tr('¿Liberar %(band)s %(mode)s de %(operator)s en %(award)s?') % {'band': row.band, 'mode': row.mode, 'operator': row.operator.username, 'award': award.name},
                   nonce, [(tr('Confirmar liberación'), 'yes')])
