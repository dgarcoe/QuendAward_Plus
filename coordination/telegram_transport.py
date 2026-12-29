"""Telegram Bot API transport without Django or database access."""

import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class BotError(Exception):
    def __init__(self, status, delay=10):
        self.status = status
        self.delay = delay


def request_bot(token, method, **params):
    request = Request(
        f'https://api.telegram.org/bot{token}/{method}',
        data=json.dumps(params).encode(),
        headers={'Content-Type': 'application/json'},
    )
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
