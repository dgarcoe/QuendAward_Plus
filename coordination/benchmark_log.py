"""Opt-in benchmark on Django's test database: manage.py test coordination.benchmark_log."""

from datetime import date, time
from statistics import median
from time import perf_counter
from uuid import uuid4

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from .diploma_rules import award_leaderboard, contacts, evaluate
from .models import Award, Diploma, Operator, QSO
from .qso_filters import scoped_log
from .qso_statistics import log_statistics


def measure(size, label, calculate):
    times = []
    for _ in range(6):
        with CaptureQueriesContext(connection) as queries:
            start = perf_counter()
            result = calculate()
            times.append((perf_counter() - start) * 1000)
    print(f'{size} QSOs | {label} | {median(times[1:]):.2f} ms | SQL {len(queries)}')
    return result


class LogBenchmark(TestCase):
    def test_log(self):
        award = Award.objects.create(name='EG1TEST', duplicate_rule='daily_band_mode')
        user = Operator.objects.create_user(username='EA1ABC')
        categories = [Diploma(award=award, name=str(n), minimum=n) for n in (3, 5, 7, 15)]
        for start, size in [(0, 1000), (1000, 10000)]:
            QSO.objects.bulk_create(
                [
                    QSO(
                        award=award,
                        operator=user,
                        call=f'EA1{i % 500:03}',
                        band='20m',
                        mode='SSB',
                        qso_date=date(2026, 1, i // 1000 + 1),
                        time_on=time(i // 500 % 2),
                        batch_id=uuid4(),
                    )
                    for i in range(start, size)
                ],
                batch_size=500,
            )
            _, stats = measure(size, 'stats', lambda: log_statistics(scoped_log(user, award, {})))
            board = measure(size, 'board', lambda: award_leaderboard(award, categories))
            result = measure(
                size, 'one', lambda: evaluate(categories[0], 'EA1000', contacts(award, 'EA1000'))
            )
            self.assertEqual(stats['valid_count'], size // 2)
            self.assertEqual(len(board), 500)
            self.assertEqual(result['minimum'], size // 1000)
