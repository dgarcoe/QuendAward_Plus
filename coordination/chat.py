import asyncio
import logging
import os

import aiomqtt
from asgiref.sync import async_to_sync
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .models import Award, ChatMessage, ChatRead
from .services import require_access

BROKER = os.getenv('CHAT_MQTT_HOST')
PAGE = 100


def room(request, pk):
    award = get_object_or_404(Award, pk=pk)
    require_access(request.user, award)
    return award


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
    from .views import visible_awards
    award = room(request, pk)
    if request.method == 'POST':
        content = request.POST.get('content', '').strip()
        if not 0 < len(content) <= 500:
            return JsonResponse({'error': 'Escribe entre 1 y 500 caracteres.'}, status=400)
        with transaction.atomic():
            # Serialize inserts per room so a committed cursor never skips an earlier insert.
            Award.objects.select_for_update().get(pk=pk)
            ChatMessage.objects.create(award=award, operator=request.user, content=content)
            if BROKER:
                transaction.on_commit(lambda: async_to_sync(publish)(pk))
        if request.headers.get('Accept') == 'application/json':
            return JsonResponse({'ok': True}, status=201)
        return redirect('chat', pk=pk)
    return render(request, 'coordination/chat.html', {
        'award': award, 'awards': visible_awards(request.user), 'tab': 'chat',
        'messages_chat': reversed(list(award.chat_messages.select_related('operator').order_by('-pk')[:PAGE]))
    })


@login_required
@never_cache
def state(request, pk):
    award = room(request, pk)
    qs = award.chat_messages.order_by('pk')
    last_read = ChatRead.objects.filter(award=award, operator=request.user).values_list('last_id', flat=True).first() or 0
    data = {'unread': qs.filter(pk__gt=last_read).exclude(operator=request.user).count(),
            'mqtt': bool(BROKER)}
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
    award = room(request, pk)
    value = request.POST.get('last', '')
    if not value.isascii() or not value.isdigit() or len(value) > 18:
        return JsonResponse({'error': 'Mensaje no válido'}, status=400)
    message = get_object_or_404(ChatMessage, award=award, pk=int(value))
    marker, _ = ChatRead.objects.get_or_create(award=award, operator=request.user)
    ChatRead.objects.filter(pk=marker.pk, last_id__lt=message.pk).update(last_id=message.pk)
    return JsonResponse({'ok': True})


@login_required
@never_cache
def events(request, pk):
    room(request, pk)
    if not BROKER:
        return JsonResponse({"error": "MQTT no configurado"}, status=503)
    async def stream():
        try:
            async with aiomqtt.Client(BROKER, timeout=3) as client:
                await client.subscribe(topic(pk))
                yield b'data: sync\n\n'
                async with asyncio.timeout(45):
                    async for _ in client.messages:
                        yield b'data: sync\n\n'
        except (aiomqtt.MqttError, TimeoutError):
            pass
    response = StreamingHttpResponse(stream(), content_type='text/event-stream')
    response['X-Accel-Buffering'] = 'no'
    return response
