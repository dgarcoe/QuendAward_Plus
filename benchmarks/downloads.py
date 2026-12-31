"""Private benchmark entry point. Run only via deploy/test-downloads.sh."""
import io
import math
import os
import random
import socket
import subprocess
import sys
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, time as utc_time
from pathlib import Path
from statistics import median

import requests
from django.conf import settings
from django.core.asgi import get_asgi_application
from django.core.management import call_command
from django.db import connection
from django.urls import path
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
settings.configure(
    SECRET_KEY='isolated-benchmark', USE_I18N=False, ALLOWED_HOSTS=['127.0.0.1'],
    ROOT_URLCONF=__name__, INSTALLED_APPS=['django.contrib.auth', 'django.contrib.contenttypes',
        'django.contrib.sessions', 'coordination'], AUTH_USER_MODEL='coordination.Operator',
    DATABASES={'default': dict(ENGINE='django.db.backends.postgresql', USER='bench',
        NAME='bench', PASSWORD=os.environ['BENCH_PASSWORD'], HOST='qa-bench-db', PORT=5432)},
    TRUST_REAL_IP=True, PUBLIC_QUERY_LIMIT=30, PUBLIC_DOWNLOAD_LIMIT=10,
    PUBLIC_RENDER_SLOTS=4, PUBLIC_QUEUE_SIZE=20, PUBLIC_QUEUE_SECONDS=25,
    MIDDLEWARE=['django.contrib.sessions.middleware.SessionMiddleware',
                'coordination.request_limits.RequestLimits'],
    MIGRATION_MODULES=dict.fromkeys(('coordination', 'auth', 'sessions', 'contenttypes')),
    STATIC_URL='/static/', TEMPLATES=[{'BACKEND':'django.template.backends.django.DjangoTemplates',
                                       'DIRS':[ROOT / 'templates']}],
)
application = get_asgi_application()
from coordination import qsl, diplomas, render_queue
from coordination.models import Award, Diploma, DiplomaIssue, Operator, QSO, QSLCard, RenderTicket

urlpatterns = [
    path('qsl/<str:callsign>/', qsl.public, name='qsl-callsign'),
    path('diplomas/<str:callsign>/', diplomas.public, name='diploma-public'),
    path('verify/<uuid:token>/', diplomas.verify, name='diploma-verify'),
    path('downloads/position/', render_queue.position, name='download-position'),
    path('language/', lambda r: None, name='choose-language'),
]


def picture(size):
    buf = io.BytesIO()
    Image.effect_noise(size, 25).convert('RGB').save(buf, 'JPEG', quality=90)
    return buf.getvalue()


def seed():
    if connection.introspection.table_names():
        raise RuntimeError('Expected an empty, isolated database')
    call_command('migrate', run_syncdb=True, verbosity=0)
    award = Award.objects.create(name='EG40RKV')
    ops = [Operator.objects.create(username=f'TEST{i}') for i in range(8)]
    QSO.objects.bulk_create([
        QSO(award=award, operator=ops[i%8], batch_id=uuid.uuid4(), call=f'EA{i//5:05}',
            band=['10m','15m','20m','40m','80m'][i%5], mode='SSB',
            qso_date=date(2026,12,30), time_on=utc_time(i//3600, i//60%60, i%60),
            rst_sent='59', rst_rcvd='59') for i in range(10000)], batch_size=500)
    image = picture((1650,1050))
    card = QSLCard.objects.create(award=award, artwork=image, front_artwork=image, enabled=True)
    card.layout = qsl.defaults(card)
    card.save()
    image = picture((2100,1485))
    for name, count in zip(['Bronce','Plata','Oro','Platino'], [3,5,7,15]):
        Diploma.objects.create(award=award, name=name, enabled=True, artwork=image, minimum=count)


BASE = 'http://127.0.0.1:35491/'


def download(i):
    card = i%2 == 0
    data = dict(call=f'EA{i:05}', day='2026-12-30')
    data.update({'format':'PDF'} if card else {'download':'1'})
    url = BASE + ('qsl' if card else 'diplomas') + '/EG40RKV/'
    started = time.monotonic()
    with requests.Session() as client:
        client.trust_env = False
        for attempt in range(4):
            response = client.post(url, data=data, timeout=40, allow_redirects=False,
                headers={'Connection':'close', 'X-Real-IP': f'192.0.2.{i+1}', 'X-Download-ID': str(uuid.uuid4())})
            if response.status_code == 503 and response.headers.get('X-Download-Queue') == 'busy' and attempt < 3:
                time.sleep(int(response.headers['Retry-After']) + random.randint(1,2))
                continue
            if response.status_code == 200:
                assert response.content.startswith(b'%PDF') and response.content.rstrip().endswith(b'%%EOF')
            return response.status_code, attempt, time.monotonic()-started


def run():
    seed()
    server = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'downloads:application',
        '--host', '127.0.0.1', '--port', '35491', '--workers', '2', '--no-access-log'],
        cwd=Path(__file__).parent)
    try:
        for _ in range(100):
            try:
                with socket.create_connection(('127.0.0.1',35491), timeout=1):
                    break
            except OSError:
                time.sleep(.2)
        offset = 0
        success = 0
        for n in (4, 20, 24, 32, 32, 32, 4):
            with ThreadPoolExecutor(max_workers=n) as pool:
                results = list(pool.map(download, range(offset, offset+n)))
            offset += n
            codes = Counter(row[0] for row in results)
            success += codes[200]
            times = sorted(row[2] for row in results)
            print(f'{n} clients: {dict(codes)} retries={sum(r[1] for r in results)} '
                  f'p50={median(times):.2f}s p95={times[math.ceil(.95*n)-1]:.2f}s max={max(times):.2f}s', flush=True)
            assert not RenderTicket.objects.exists()
        recorded = QSLCard.objects.get().downloads + sum(DiplomaIssue.objects.values_list('downloads', flat=True))
        assert recorded == success == offset, (recorded, success, offset)
        print(f'PASS: {success} PDFs, matching counters, empty queue')
    finally:
        server.terminate()
        server.wait(timeout=45)


if __name__ == '__main__':
    run()
