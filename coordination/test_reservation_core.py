"""Run without Django using python -S -m unittest coordination.test_reservation_core."""

import ast
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, call

from .reservations import application, domain


class ReservationCoreTests(unittest.TestCase):
    def setUp(self):
        self.store = Mock(spec=application.Reservations)
        self.store.occupied.return_value = False
        self.slot = domain.Slot('20m', 'SSB')
        self.plan = {'20m': ['SSB'], '30m': ['CW']}

    def reserve(self, slot, operating=True):
        return application.reserve(self.store, slot, operating=operating, plan=self.plan)

    def test_inactive_and_disabled_slots_do_not_touch_storage(self):
        with self.assertRaises(domain.InactiveAward):
            self.reserve(self.slot, operating=False)
        for band in ('30m', 'unknown'):
            with self.assertRaises(domain.DisabledSlot):
                self.reserve(domain.Slot(band, 'SSB'))
        self.assertEqual(self.store.mock_calls, [])

    def test_occupied_destination_never_replaces_the_current_slot(self):
        self.store.occupied.return_value = True
        with self.assertRaises(domain.OccupiedSlot):
            self.reserve(self.slot)
        self.assertEqual(self.store.mock_calls, [call.occupied(self.slot)])

    def test_check_precedes_atomic_replacement(self):
        self.store.replace_current.return_value = 41
        self.assertEqual(self.reserve(self.slot), 41)
        self.assertEqual(
            self.store.mock_calls, [call.occupied(self.slot), call.replace_current(self.slot)]
        )

    def test_only_active_owner_or_admin_can_release(self):
        for active in (False, True):
            for owner in (False, True):
                for admin in (False, True):
                    self.assertEqual(
                        domain.may_release(active=active, owner=owner, administrator=admin),
                        active and (owner or admin),
                    )

    def test_core_import_boundary(self):
        allowed = sys.stdlib_module_names
        for module in (domain, application):
            tree = ast.parse(Path(module.__file__).read_text(encoding='utf-8'))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertIn(alias.name.split('.')[0], allowed)
                if isinstance(node, ast.ImportFrom):
                    name = '.' * node.level + (node.module or '')
                    if module is application and name == '.domain':
                        continue
                    self.assertIn(name.split('.')[0], allowed)
