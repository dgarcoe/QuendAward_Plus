from unittest import TestCase

from .logbook.domain import duplicate_dimensions
from .scoring_modes import scoring_mode


class DuplicatePolicyTests(TestCase):
    def test_only_mode_rules_can_group_families(self):
        for points in (False, True):
            for grouping in (False, True):
                mode = 'mode_family' if points and grouping else 'mode'
                for rule, expected in {
                    'none': (),
                    'once': ('call',),
                    'daily': ('call', 'qso_date'),
                    'daily_band': ('call', 'qso_date', 'band'),
                    'band_mode': ('call', 'band', mode),
                    'daily_band_mode': ('call', 'qso_date', 'band', mode),
                }.items():
                    with self.subTest(rule=rule, points=points, grouping=grouping):
                        self.assertEqual(
                            duplicate_dimensions(rule, uses_points=points, group_modes=grouping),
                            expected,
                        )

    def test_scoring_families(self):
        modes = ['USB', 'LSB', 'CWR', 'PSK31', 'BPSK63', 'QPSK125', 'FT4', 'FT8']
        self.assertEqual(
            list(map(scoring_mode, modes)),
            ['SSB', 'SSB', 'CW', 'PSK', 'PSK', 'PSK', 'FT4', 'FT8'],
        )
