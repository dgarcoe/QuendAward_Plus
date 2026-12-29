"""MQTT notifications contain only a room change signal, never chat content."""

import asyncio
import logging

import aiomqtt


def topic(pk):
    return f'quendaward/chat/{pk}/changed'


async def publish(host, pk):
    try:
        async with aiomqtt.Client(host, timeout=2) as client:
            await client.publish(topic(pk), b'1', qos=1)
    except aiomqtt.MqttError:
        logging.getLogger(__name__).warning('Aviso MQTT pendiente de sincronización para %s', pk)


async def changes(host, keys, *, signal):
    try:
        async with aiomqtt.Client(host, timeout=3) as client:
            await client.subscribe([(topic(key), 0) for key in keys])
            yield signal
            async with asyncio.timeout(45):
                async for _ in client.messages:
                    yield signal
    except (aiomqtt.MqttError, TimeoutError):
        pass
