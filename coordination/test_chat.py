from asgiref.sync import async_to_sync, sync_to_async
from django.test import Client, TransactionTestCase
from django.urls import reverse
from unittest import skipUnless
import asyncio
import os

from .models import Award, Operator


class ChatTests(TransactionTestCase):
    def setUp(self):
        self.award = Award.objects.create(name='EG1CHAT', is_restricted=True)
        self.clients = []
        for name in ['EA1AAA', 'EA2BBB', 'EA3CCC']:
            user = Operator.objects.create_user(username=name)
            client = Client()
            client.force_login(user)
            self.clients.append(client)
            if name != 'EA3CCC':
                self.award.members.add(user)
        self.sender, self.reader, self.outsider = self.clients

    def url(self, name):
        return reverse(name, args=[self.award.pk])

    def send(self, content):
        return self.sender.post(self.url('chat'), {'content': content},
                                HTTP_ACCEPT='application/json')

    def test_room_scope_and_read_cursor(self):
        for name in ['chat-state', 'chat-events', 'chat']:
            self.assertEqual(self.outsider.get(self.url(name)).status_code, 403)
        self.assertEqual(self.outsider.post(self.url('chat-read'), {'last': 1}).status_code, 403)
        self.assertEqual(self.send('Primer mensaje').status_code, 201)
        first = self.reader.get(self.url('chat-state'), {'after': 'latest'}).json()
        self.assertEqual(first['unread'], 1)
        last = first['messages'][0]['id']
        self.reader.post(self.url('chat-read'), {'last': last})
        self.assertEqual(self.reader.get(self.url('chat-state')).json()['unread'], 0)
        self.send('Durante la desconexión')
        recovered = self.reader.get(self.url('chat-state'), {'after': last}).json()
        self.assertEqual([m['content'] for m in recovered['messages']], ['Durante la desconexión'])
        self.assertEqual(self.sender.get(self.url('chat-state')).json()['unread'], 0)

    @skipUnless(os.getenv('CHAT_MQTT_HOST'), 'Requiere un broker MQTT de prueba')
    def test_live_notification_between_sessions(self):
        async def exchange():
            response = await sync_to_async(self.reader.get)(self.url('chat-events'))
            stream = response.streaming_content
            async with asyncio.timeout(8):
                self.assertIn(b'sync', await anext(stream))
                posted = await sync_to_async(self.send)('Mensaje en directo')
                self.assertEqual(posted.status_code, 201)
                self.assertIn(b'sync', await anext(stream))
            await stream.aclose()
        async_to_sync(exchange)()

    def test_shared_rooms_permissions_and_unread_totals(self):
        general = reverse('chat-room', args=['general'])
        admin = reverse('chat-room', args=['admins'])
        self.assertContains(self.outsider.get(general), 'General')
        self.assertNotContains(self.outsider.get(general), self.award.name)
        self.assertEqual(self.outsider.post(admin, {'content': 'Mensaje'}).status_code, 403)
        self.sender.post(general, {'content': 'Aviso general'})
        self.send('Aviso de actividad')
        url = reverse('chat-room-state', args=['general'])
        self.assertEqual(self.reader.get(url).json()['total'], 2)
        self.assertEqual(self.outsider.get(url).json()['total'], 1)
        self.award.is_active = False
        self.award.save()
        self.assertNotContains(self.reader.get(general), self.award.name)
        self.assertEqual(self.reader.get(self.url('chat-state')).status_code, 404)
        self.assertEqual(self.reader.get(url).json()['total'], 1)
        manager = Operator.objects.create_user(username='EA4DDD', is_coordinator=True)
        self.reader.force_login(manager)
        self.assertContains(self.reader.get(admin), 'Administración')
        self.reader.post(admin, {'content': 'Mensaje privado'})
        self.assertEqual(self.sender.get(url).json()['total'], 0)

    def test_quote_scoped_to_room_and_removed_with_original(self):
        self.send('¿Frecuencia?')
        state_url = self.url('chat-state')
        first = self.reader.get(state_url, {'after': 'latest'}).json()['messages'][0]
        data = {'reply_to': first['id'], 'content': '14.250 MHz'}
        general = reverse('chat-room', args=['general'])
        self.assertEqual(self.reader.post(general, data).status_code, 404)
        self.reader.post(self.url('chat'), data)
        latest = self.reader.get(state_url, {'after': first['id']}).json()['messages'][0]
        self.assertEqual(latest['quote'], {'author': 'EA1AAA', 'text': '¿Frecuencia?'})
        self.assertContains(self.reader.get(self.url('chat')), '<blockquote>')
        moderate = reverse('chat-moderate', args=[self.award.pk])
        remove = {'action': 'message', 'message': first['id']}
        self.assertEqual(self.reader.post(moderate, remove).status_code, 403)
        self.reader.force_login(Operator.objects.create_user(username='EA1MOD', is_coordinator=True))
        self.reader.post(moderate, remove)
        state = self.reader.get(state_url, {'after': 'latest'}).json()
        self.assertTrue(state['revision'])
        self.assertEqual(len(state['messages']), 1)
        self.assertIsNone(state['messages'][0]['quote'])
        self.assertEqual(self.reader.post(moderate, {'action': 'all'}).status_code, 400)

    def test_reservation_events_include_switch_and_single_release(self):
        from .services import reserve, release
        operator = Operator.objects.get(username='EA1AAA')
        reserve(operator, self.award.pk, '20m', 'SSB')
        row = reserve(operator, self.award.pk, '40m', 'CW')
        release(operator, row.pk)
        release(operator, row.pk)
        entries = self.reader.get(self.url('chat-state'), {'after': 'latest'}).json()['messages']
        self.assertEqual(len(entries), 4)
        self.assertTrue(all(entry['system'] for entry in entries))
        self.assertIn('liberado 20m en SSB', entries[1]['content'])
