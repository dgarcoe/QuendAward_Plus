from datetime import date

from django.test import SimpleTestCase

from .diploma_rules import evaluate, matrix
from .diploma_scoring import mode_breakdown
from .models import Award, Diploma


class ScoringTests(SimpleTestCase):
    def setUp(self):
        self.award = Award(name='EG1TEST', diploma_rates={'SSB': 5, 'CW': 10})
        self.rows = [
            ('EA1A', date(2026, 1, 1), '20m', 'USB'),
            ('EA1A', date(2026, 1, 2), '40m', 'CWR'),
            ('EA1A', date(2026, 1, 2), '40m', 'OTHER'),
        ]

    def test_points_match_public_grid_even_with_unpriced_mode(self):
        category = Diploma(award=self.award, rules={'system': 'shared'}, points=15, per_qso=99)
        result = evaluate(category, 'EA1A', self.rows)
        modes, grid = matrix(self.rows)
        breakdown, total, scored = mode_breakdown(self.rows, modes, grid, self.award.diploma_rates)
        self.assertTrue(result['earned'])
        self.assertEqual(result['points'], 15)
        self.assertEqual(total, result['points'])
        self.assertIn(('OTHER', 1, 0, 0), breakdown)
        self.assertEqual(sum(points for _, cells in scored for _, points in cells), total)

    def test_count_threshold_does_not_use_rates(self):
        result = evaluate(Diploma(award=self.award, minimum=4), 'EA1A', self.rows)
        self.assertEqual(result['points'], 3)
        self.assertEqual(result['percent'], 75)
        self.assertFalse(result['earned'])

    def test_legacy_bonuses_only_apply_inside_date_range(self):
        category = Diploma(
            award=self.award,
            per_qso=2,
            per_day=3,
            per_pair=1,
            rules={
                'valid_from': '2026-01-02',
                'special_day': '2026-01-02',
                'extra': 5,
                'plus_40m': 2,
                'per_mode': 3,
                'need_20m': True,
            },
        )
        result = evaluate(category, 'EA1A', iter(self.rows))
        self.assertEqual(result['points'], 4 + 3 + 2 + 10 + 4 + 6)
        self.assertEqual(result['pending'], ['20m'])
        self.assertFalse(result['earned'])
