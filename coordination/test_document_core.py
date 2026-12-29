from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from .documents.application import FORMATS, card_filename, issue_diploma


class DeliveryTests(TestCase):
    def test_faces_and_filenames(self):
        self.assertEqual(FORMATS['PDF'].faces, ('front', 'back'))
        self.assertEqual(card_filename('EA1A/P', 7, 2, 'PDF'), 'QSL-EA1A-P-7-2.pdf')
        for fmt, side in [('FRONT', 'front'), ('JPEG', 'back')]:
            self.assertEqual(FORMATS[fmt].faces, (side,))
            self.assertEqual(FORMATS[fmt].counter, side)
            self.assertEqual(card_filename('EA1A', None, 1, fmt), f'QSL-EA1A-1.{side}.jpg')

    def test_failed_render_and_retry(self):
        category = SimpleNamespace(pk=2)
        issue = SimpleNamespace(pk=42, serial=9)
        reserve = Mock(return_value=(category, issue))
        render = Mock(side_effect=[OSError, b'pdf'])
        record = Mock()
        ports = dict(reserve=reserve, render=render, record=record)
        with self.assertRaises(OSError):
            issue_diploma(1, 2, 'EA1A', **ports)
        record.assert_not_called()
        result = issue_diploma(1, 2, 'EA1A', **ports)
        self.assertEqual(result, (b'pdf', 'Diploma-2-00009.pdf'))
        record.assert_called_once_with(42)

    def test_rejection_prevents_render_and_count(self):
        render, record = Mock(), Mock()
        with self.assertRaises(PermissionError):
            issue_diploma(
                1,
                2,
                'EA1A',
                reserve=Mock(side_effect=PermissionError),
                render=render,
                record=record,
            )
        render.assert_not_called()
        record.assert_not_called()
