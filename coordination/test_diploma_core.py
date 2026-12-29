from datetime import date
from unittest import TestCase

from .diploma_scoring import Criteria, award_leaderboard, evaluate, leaderboard


def eligible(area, call):
    return not area or call.startswith('EA')


class DiplomaCoreTests(TestCase):
    def setUp(self):
        self.rows = [
            ('EA1A', date(2026, 1, 1), '20m', 'USB'),
            ('EA1A', date(2026, 1, 2), '40m', 'CW'),
            ('EA1B', date(2026, 1, 2), '20m', 'CWR'),
            ('EA1B', date(2026, 1, 2), '40m', 'LSB'),
            ('F1A', date(2026, 1, 2), '40m', 'USB'),
        ]
        self.options = dict(rates={'SSB': 5, 'CW': 10}, applies=eligible)

    def test_ties_and_threshold(self):
        category = Criteria(name='Gold', points=15, rules={'system': 'shared'})
        board = leaderboard(category, iter(self.rows), **self.options)
        self.assertEqual(
            [(r['call'], r['position']) for r in board], [('EA1A', 1), ('EA1B', 1), ('F1A', 3)]
        )
        self.assertTrue(board[0]['earned'])
        self.assertEqual(board[2]['missing'], [('points', 10)])

    def test_highest_level_and_independent_legacy_award(self):
        levels = [
            Criteria(name=name, points=n, rules={'system': 'shared'})
            for name, n in [('Silver', 5), ('Gold', 15)]
        ]
        levels.append(Criteria(name='Two days', days=2))
        board = award_leaderboard(levels, iter(self.rows), **self.options)
        self.assertEqual([r['earned'] for r in board], [['Gold', 'Two days'], ['Gold'], ['Silver']])

    def test_area_dates_bonus_and_required_band(self):
        category = Criteria(
            name='Special',
            points=6,
            required=('20m',),
            rules={
                'area': 'es',
                'valid_from': '2026-01-02',
                'valid_to': '2026-01-02',
                'special_day': '2026-01-02',
                'extra': 5,
            },
        )
        result = evaluate(category, 'EA1A', self.rows[:2], **self.options)
        self.assertEqual(result['points'], 6)
        self.assertEqual(result['pending'], ['20m'])
        self.assertFalse(result['earned'])
        excluded = evaluate(category, 'F1A', self.rows[-1:], **self.options)
        self.assertFalse(excluded['applicable'])
        self.assertEqual(excluded['points'], 0)

    def test_counting_ignores_rates_and_handles_empty_log(self):
        category = Criteria(name='Three', minimum=3)
        for size in (0, 2):
            result = evaluate(category, 'EA1A', self.rows[:size], **self.options)
            self.assertEqual(result['points'], size)
            self.assertEqual(result['percent'], int(100 * size / 3))
