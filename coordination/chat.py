import asyncio
import logging
import os

import aiomqtt
from asgiref.sync import async_to_sync
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Q
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.http import JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .models import Award, ChatMessage, ChatRead, SharedChatRoom
from .services import is_admin, require_access

BROKER = os.getenv('CHAT_MQTT_HOST')
PAGE = 100


def room(request, pk):
    if pk in ('general', 'admins'):
        if pk == 'admins' and not is_admin(request.user):
            raise PermissionDenied
        return {'shared_id': pk}
    if not str(pk).isascii() or not str(pk).isdigit() or len(str(pk)) > 18:
        raise Http404
    award = get_object_or_404(Award, pk=pk, is_active=True)
    require_access(request.user, award)
    return {'award_id': award.pk}


def rooms(user):
    from .views import visible_awards
    labels = {'general': 'General'}
    if is_admin(user):
        labels['admins'] = 'Administración'
    labels.update((str(pk), name) for pk, name in visible_awards(user).values_list('pk', 'name'))
    return labels


def unread_counts(user, labels):
    markers = {str(award or shared): last for award, shared, last in
               ChatRead.objects.filter(operator=user).values_list('award_id', 'shared_id', 'last_id')}
    scope = Q(pk__in=[])
    for key in labels:
        target = {'award_id': int(key)} if key.isdigit() else {'shared_id': key}
        scope |= Q(**target, pk__gt=markers.get(key, 0))
    counts = ChatMessage.objects.filter(scope).exclude(operator=user).order_by().values(
        'award_id', 'shared_id').annotate(total=Count('pk'))
    return {str(row['award_id'] or row['shared_id']): row['total'] for row in counts}


def topic(pk):
    return f'quendaward/chat/{pk}/changed'


async def publish(pk):
    try:
        async with aiomqtt.Client(BROKER, timeout=2) as client:
            await client.publish(topic(pk), b'1', qos=1)
    except aiomqtt.MqttError:
        logging.getLogger(__name__).warning('Aviso MQTT pendiente de sincronización para %s', pk)


@login_required
@never_cache
def index(request, pk):
    target = room(request, pk)
    if request.method == 'POST':
        content = request.POST.get('content', '').strip()
        if not 0 < len(content) <= 500:
            return JsonResponse({'error': 'Escribe entre 1 y 500 caracteres.'}, status=400)
        with transaction.atomic():
            # Serialize inserts per room so a committed cursor never skips an earlier insert.
            if 'award_id' in target:
                get_object_or_404(Award.objects.select_for_update(), pk=pk, is_active=True)
            else:
                SharedChatRoom.objects.select_for_update().get_or_create(key=pk)
            ChatMessage.objects.create(**target, operator=request.user, content=content)
            if BROKER:
                transaction.on_commit(lambda: async_to_sync(publish)(pk))
        if request.headers.get('Accept') == 'application/json':
            return JsonResponse({'ok': True}, status=201)
        return redirect('chat-room', pk=pk)
    labels = rooms(request.user)
    return render(request, 'coordination/chat.html', {
        'award': Award.objects.filter(pk=target.get('award_id')).first(), 'tab': 'chat',
        'room_key': str(pk), 'room_label': labels[str(pk)], 'rooms': labels,
        'messages_chat': reversed(list(ChatMessage.objects.filter(**target).select_related('operator').order_by('-pk')[:PAGE]))
    })


@login_required
@never_cache
def state(request, pk):
    target = room(request, pk)
    qs = ChatMessage.objects.filter(**target).order_by('pk')
    counts = unread_counts(request.user, rooms(request.user))
    data = {'unread': counts.get(str(pk), 0), 'total': sum(counts.values()),
            'counts': counts, 'mqtt': bool(BROKER)}
    cursor = request.GET.get('after')
    if cursor is not None:
        qs = qs.select_related('operator')
        if cursor == 'latest':
            rows = list(reversed(list(qs.order_by('-pk')[:PAGE])))
        elif cursor.isascii() and cursor.isdigit() and len(cursor) <= 18:
            rows = list(qs.filter(pk__gt=int(cursor))[:PAGE])
        else:
            return JsonResponse({'error': 'Cursor no válido'}, status=400)
        data['messages'] = [{'id': m.pk, 'author': m.operator.username, 'content': m.content,
                             'time': m.created_at.isoformat()} for m in rows]
        data['more'] = cursor != 'latest' and len(rows) == PAGE
    return JsonResponse(data)


@login_required
@require_POST
def read(request, pk):
    target = room(request, pk)
    value = request.POST.get('last', '')
    if not value.isascii() or not value.isdigit() or len(value) > 18:
        return JsonResponse({'error': 'Mensaje no válido'}, status=400)
    message = get_object_or_404(ChatMessage, **target, pk=int(value))
    marker, _ = ChatRead.objects.get_or_create(**target, operator=request.user)
    ChatRead.objects.filter(pk=marker.pk, last_id__lt=message.pk).update(last_id=message.pk)
    return JsonResponse({'ok': True})


@login_required
@never_cache
def events(request, pk):
    room(request, pk)
    if not BROKER:
        return JsonResponse({"error": "MQTT no configurado"}, status=503)
    keys = rooms(request.user)

    async def stream():
        try:
            async with aiomqtt.Client(BROKER, timeout=3) as client:
                await client.subscribe([(topic(key), 0) for key in keys])
                yield b'data: sync\n\n'
                async with asyncio.timeout(45):
                    async for _ in client.messages:
                        yield b'data: sync\n\n'
        except (aiomqtt.MqttError, TimeoutError):
            pass
    response = StreamingHttpResponse(stream(), content_type='text/event-stream')
    response['X-Accel-Buffering'] = 'no'
    return response
