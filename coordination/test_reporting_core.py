"""Run without site-packages: python -S -m unittest coordination.test_reporting_core."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as Row
from unittest import TestCase
from unittest.mock import Mock

from .documents.application import account_card, card_groups, diploma_progress, render_card
from .reporting.application import award_summary, contact_page, log_report, metrics
from .reporting.contacts import summarize_contacts
from .reporting.domain import directory, occupancy, radio_status
from .radio_catalog import BANDS


class ReportingTests(TestCase):
    def test_return_to_previous(self):
        items = [Row(pk=i, is_active=True, finished=i == 2) for i in [1, 2]]
        self.assertEqual(directory(items, 2, None)['items'], items[1:])
        self.assertEqual(directory(items, 2, 'current')['items'], items[:1])

    def test_private_summary_never_creates_links(self):
        reader = Mock()
        reader.summary.return_value = {'published': 0, 'card': None}
        link = Mock()
        result = award_summary(reader, card_link=link, diploma_link=link)
        self.assertEqual(result['qsl_url'], '')
        link.assert_not_called()

    def test_utc_and_rate(self):
        now = datetime(2027, 1, 1, 0, 5, tzinfo=timezone(timedelta(hours=1)))
        reader = Mock()
        metrics(reader, None, now)
        self.assertEqual(reader.totals.call_args.args[0].year, 2026)
        reader.live.return_value = (2, None)
        slot = Row(started_at=now-timedelta(seconds=59), operator_id=1, mode='SSB', band='20m')
        self.assertIsNone(metrics(reader, slot, now)['rate'])
        self.assertEqual(metrics(reader, slot, now+timedelta(seconds=1))['rate'], 120)

    def test_signal_boundary(self):
        now = datetime.now(timezone.utc)
        self.assertEqual(radio_status(now, False, now-timedelta(seconds=55), 14250000), (True,'14250.00'))
        self.assertEqual(radio_status(now, False, now-timedelta(seconds=56), 14250000), (False,''))
        self.assertEqual(radio_status(now, True, now, 14250000), (False,''))

    def test_slots(self):
        plan = {key: ['CW','SSB'] if key == '20m' else [] for key in BANDS}
        slots = [Row(operator_id=1, band='20m', mode='SSB')]
        self.assertEqual(occupancy(slots, 1, True, plan)['free_count'], 1)
        self.assertEqual(occupancy([], 1, False, plan)['free_count'], 0)

    def test_untrusted_sort_and_export_scope(self):
        reader = Mock()
        reader.statistics.return_value = ([(1,False),(2,True)], {'charts':{'operators':[{'operator':'A','count':1}]}})
        _, _, count = log_report(reader, contacts=True, sort='--bad', filtered=True,
                                 manager=False, username='A', activation_totals=None)
        reader.statistics.assert_called_once_with('date', True)
        self.assertEqual(count, 1)

    def test_missing_row_between_queries(self):
        reader = Mock()
        reader.contacts.return_value = [Row(pk=2),Row(pk=1)]
        rows = contact_page(reader, [(1,True),(3,False),(2,False)])
        self.assertEqual([(r.pk,r.is_duplicate) for r in rows], [(1,True),(2,False)])

    def test_one_pass_contact_summary(self):
        now = datetime.now(timezone.utc)
        rows = ((i,'EA1ABC','IN52','20m','CW','OP',now.date(),now.time(),i==2,None) for i in [1,2])
        locations = Mock()
        index, result = summarize_contacts(rows, resolve=lambda call: ('Spain','EA'), locations=locations)
        self.assertEqual(index, [(1,False),(2,True)])
        self.assertEqual(result['valid_count'], 1)
        self.assertEqual(result['unique_count'], 1)
        self.assertEqual(locations.add.call_count, 2)

    def test_frequency_review(self):
        from .reporting.contacts import frequency_issue
        from decimal import Decimal
        for value in ('14', '14.350'):
            self.assertEqual(frequency_issue('20M', Decimal(value)), '')
        self.assertEqual(frequency_issue('20m', Decimal('7.1')), 'mismatch')
        self.assertEqual(frequency_issue('20m', None), 'missing')
        self.assertEqual(frequency_issue('SAT', Decimal('145')), '')

    def test_map_breakdown_indexes_ranked_points_and_missing_contacts(self):
        from .contact_map import ContactMap
        locations = ContactMap()
        for grid, band in [('FN31', '40m'), ('IN52', '20m'), ('IN52', '20m'), ('', '40m')]:
            locations.add(grid, '', 1, band=band, mode='CW')
        data = locations.data()
        self.assertEqual(data['points'][0][4], 'IN52')
        self.assertEqual(data['breakdown'], [
            [1, '40m', 'CW', 1], [0, '20m', 'CW', 2], [-1, '40m', 'CW', 1],
        ])

    def test_proof_does_not_increment_counters(self):
        record = Mock()
        item = Row(pk=3, starts=None)
        for fmt in ['PREVIEW','PDF']:
            output = render_card(item,'EA1/A',[],1,1,fmt,render=lambda *args: b'ok')
            account_card(output,item,fmt,record=record)
        record.assert_called_once_with(item,'PDF')
        self.assertEqual(output.filename,'QSL-EA1-A-1.pdf')

    def test_page_scope(self):
        groups = card_groups([(Row(pk=1),[1]),(Row(pk=2),[2])], '2', '3', downloading=True,
                             paginate=lambda rows, page: (rows,page))
        self.assertEqual([page for _, page in groups], [([2],'3')])

    def test_categories_share_filtered_rows(self):
        evaluate = Mock(side_effect=lambda category,call,rows: {'earned':category<=len(rows)})
        _, result = diploma_progress([1,2],'EA1ABC',iter([1]),{},evaluate=evaluate,
            counts=len,matrix=lambda rows:([],[]),breakdown=lambda *args:([],0,[]))
        self.assertEqual(result['earned_count'], 1)
        self.assertIs(evaluate.call_args_list[0].args[2],evaluate.call_args_list[1].args[2])

    def test_core_import_boundaries(self):
        import ast
        from pathlib import Path

        root = Path(__file__).parent
        modules = ['radio_catalog.py', 'statistics.py', 'reporting/domain.py',
                   'reporting/application.py', 'reporting/contacts.py', 'documents/application.py']
        forbidden = {'django', 'PIL', 'models', 'django_adapter', 'web', 'requests', 'psycopg'}
        for module in modules:
            tree = ast.parse((root / module).read_text(encoding='utf-8'))
            for node in ast.walk(tree):
                if isinstance(node, (ast.ImportFrom, ast.Import)):
                    paths = [getattr(node, 'module', '') or ''] + [a.name for a in node.names]
                    for path in paths:
                        self.assertFalse(forbidden.intersection(path.split('.')), (module, path))
