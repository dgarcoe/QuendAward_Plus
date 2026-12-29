from io import BytesIO
from types import SimpleNamespace
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import patch
from urllib.error import HTTPError

from .dx_transport import classify_reply
from .telegram_transport import BotError, request_bot


class TransportTests(TestCase):
    @patch('coordination.telegram_transport.urlopen')
    def test_api_retry_delay(self, send):
        send.side_effect = HTTPError(
            'test', 429, 'busy', {}, BytesIO(b'{"parameters":{"retry_after":37}}')
        )
        with self.assertRaises(BotError) as error:
            request_bot('test', 'getUpdates')
        self.assertEqual((error.exception.status, error.exception.delay), (429, 37))

    @patch('coordination.telegram_transport.urlopen')
    def test_api_success(self, send):
        send.return_value = BytesIO(b'{"ok":true,"result":[1]}')
        self.assertEqual(request_bot('test', 'getUpdates', offset=7), [1])
        self.assertEqual(send.call_args.args[0].data, b'{"offset": 7}')

    def test_echo_is_not_confirmation(self):
        spot = SimpleNamespace(spotter='EA1A', spotted='EG1A', frequency=14250)
        for reply, status in [
            ('DX 14250.0 EG1A>', 'unknown'),
            ('DX de EA1A: 14250.0 EG1A', 'confirmed'),
            ('duplicate>', 'failed'),
        ]:
            self.assertEqual(classify_reply(spot, reply)[0], status)


class ChatTransportTests(IsolatedAsyncioTestCase):
    @patch('coordination.mqtt_transport.aiomqtt.Client')
    async def test_only_subscribe_to_selected_rooms(self, factory):
        from .mqtt_transport import changes
        from unittest.mock import AsyncMock

        client = factory.return_value.__aenter__.return_value
        client.subscribe = AsyncMock()
        signals = changes('localhost', ['general', 3], signal=b'sync')
        self.assertEqual(await anext(signals), b'sync')
        client.subscribe.assert_awaited_once_with(
            [('quendaward/chat/general/changed', 0), ('quendaward/chat/3/changed', 0)]
        )
        await signals.aclose()
        factory.return_value.__aexit__.assert_awaited_once()
