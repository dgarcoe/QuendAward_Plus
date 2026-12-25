"""Bounded FIFO admission for QSL and diploma downloads."""

from collections import deque
from contextlib import contextmanager
from datetime import timedelta
from threading import Condition
from time import monotonic, sleep

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from .models import RenderTicket

LOCK_NAMESPACE = 0x51415744


class LocalQueue:
    """Single-process fallback for local SQLite development."""

    def __init__(self):
        self.condition = Condition()
        self.waiters = deque()
        self.active = 0

    def acquire(self):
        ticket = object()
        with self.condition:
            if len(self.waiters) >= settings.PUBLIC_QUEUE_SIZE:
                return False
            self.waiters.append(ticket)
            try:
                ready = self.condition.wait_for(
                    lambda: (
                        self.waiters[0] is ticket and self.active < settings.PUBLIC_RENDER_SLOTS
                    ),
                    timeout=settings.PUBLIC_QUEUE_SECONDS,
                )
                if ready:
                    self.active += 1
                return ready
            finally:
                self.waiters.remove(ticket)
                self.condition.notify_all()

    def release(self):
        with self.condition:
            self.active -= 1
            self.condition.notify_all()


local = LocalQueue()


def try_slot(cursor):
    for index in range(settings.PUBLIC_RENDER_SLOTS):
        cursor.execute('SELECT pg_try_advisory_lock(%s, %s)', [LOCK_NAMESPACE, index])
        if cursor.fetchone()[0]:
            return index
    return None


def unlock(index):
    with connection.cursor() as cursor:
        cursor.execute('SELECT pg_advisory_unlock(%s, %s)', [LOCK_NAMESPACE, index])


@contextmanager
def postgres_slot():
    # Serialize admission only. Do not hold an open transaction while waiting or rendering.
    ticket = slot = None
    deadline = monotonic() + settings.PUBLIC_QUEUE_SECONDS
    try:
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_xact_lock(%s, -1)', [LOCK_NAMESPACE])
            now = timezone.now()
            RenderTicket.objects.filter(expires_at__lte=now).delete()
            waiting = RenderTicket.objects.count()
            if not waiting:
                slot = try_slot(cursor)
            if slot is None and waiting < settings.PUBLIC_QUEUE_SIZE:
                ticket = RenderTicket.objects.create(
                    expires_at=now + timedelta(seconds=settings.PUBLIC_QUEUE_SECONDS)
                )

        while ticket is not None and monotonic() < deadline:
            # Only the oldest live ticket can claim a slot. Other clients back off.
            ahead = RenderTicket.objects.filter(
                pk__lt=ticket.pk, expires_at__gt=timezone.now()
            ).count()
            if not ahead:
                with transaction.atomic(), connection.cursor() as cursor:
                    current = RenderTicket.objects.select_for_update().filter(pk=ticket.pk).first()
                    if not current or current.expires_at <= timezone.now():
                        break
                    slot = try_slot(cursor)
                    if slot is not None:
                        current.delete()
                        ticket = None
                        break
            sleep(min(0.05 + ahead * 0.02, 0.45, max(0, deadline - monotonic())))
        yield slot is not None
    finally:
        if slot is not None:
            unlock(slot)
        if ticket is not None:
            ticket.delete()


@contextmanager
def render_slot():
    if connection.vendor == 'postgresql':
        with postgres_slot() as acquired:
            yield acquired
        return
    acquired = local.acquire()
    try:
        yield acquired
    finally:
        if acquired:
            local.release()
