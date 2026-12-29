from datetime import date, time
from uuid import uuid4

from django.test import TestCase
from django.urls import reverse

from .models import Award, Operator, QSO


class ActivityDuplicates(TestCase):
    def setUp(self):
        self.award = Award.objects.create(name='EG1TEST')
        self.url = reverse('qso-log', args=[self.award.pk])
        self.a = Operator.objects.create_user(username='EA1A')
        self.b = Operator.objects.create_user(username='EA1B')
        self.award.managers.add(self.a)
        self.client.force_login(self.a)

    def add(self, user, hour, day=1, band='20m', mode='SSB', call='EA2Z'):
        return QSO.objects.create(
            operator=user,
            award=self.award,
            call=call,
            qso_date=date(2026, 12, day),
            time_on=time(hour),
            band=band,
            mode=mode,
            batch_id=uuid4(),
        )

    def test_sql_families_match_scoring(self):
        from .logbook.django_adapter import scoring_mode_expression
        from .scoring_modes import scoring_mode

        for hour, mode in enumerate(
            ['USB', 'LSB', 'CWR', 'PSK31', 'BPSK63', 'QPSK125', 'FT4', 'FT8']
        ):
            self.add(self.a, hour, mode=mode)
        rows = QSO.objects.annotate(family=scoring_mode_expression())
        for row in rows:
            self.assertEqual(row.family, scoring_mode(row.mode))

    def test_rules(self):
        self.add(self.b, 12)
        self.add(self.a, 10)
        self.add(self.b, 13, mode='CW')
        self.add(self.b, 14, band='40m')
        self.add(self.b, 0, day=2)
        self.add(self.b, 15, call='EA3Z')
        for rule, count in [
            ('none', 0),
            ('band_mode', 2),
            ('daily_band_mode', 1),
            ('daily_band', 2),
            ('daily', 3),
            ('once', 4),
        ]:
            self.award.duplicate_rule = rule
            self.award.save()
            self.assertEqual(QSO.activity_duplicates(self.award).count(), count, rule)
        self.assertEqual(QSO.objects.count(), 6)

    def test_visibility_filter_export_and_recalculation(self):
        self.award.duplicate_rule = 'once'
        self.award.save()
        self.add(self.b, 12, day=2)
        first = self.add(self.a, 10)
        self.client.force_login(self.b)
        page = self.client.get(self.url, {'date_from': '2026-12-02'})
        self.assertEqual(page.context['qso_count'], 1)
        self.assertTrue(page.context['qsos'][0].is_duplicate)
        self.assertEqual(self.client.get(self.url, {'qso_status': 'valid'}).context['qso_count'], 1)
        self.assertEqual(
            self.client.get(self.url, {'qso_status': 'duplicate'}).context['qso_count'], 1
        )
        export = reverse('qso-export', args=[self.award.pk])
        self.assertNotIn(b'EA2Z', self.client.get(export, {'qso_status': 'valid'}).content)
        self.assertIn(b'EA2Z', self.client.get(export).content)
        first.delete()
        self.assertEqual(self.client.get(self.url, {'qso_status': 'valid'}).context['qso_count'], 1)

    def test_tie(self):
        self.award.duplicate_rule = 'daily'
        self.add(self.a, 10)
        second = self.add(self.b, 10)
        self.assertEqual(QSO.activity_duplicates(self.award).get(), second)

    def test_manager_sets_rule(self):
        url = reverse('manage-award', args=[self.award.pk])
        data = dict(name=self.award.name, is_active='on', duplicate_rule='once')
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.award.refresh_from_db()
        self.assertEqual(self.award.duplicate_rule, 'once')
        self.add(self.a, 12)
        self.add(self.b, 13)
        page = self.client.get(self.url)
        self.assertEqual(page.context['valid_count'], 1)
        self.assertEqual(page.context['duplicate_count'], 1)
        self.client.force_login(self.b)
        self.assertEqual(self.client.post(url, data).status_code, 403)

    def test_bad_filters_return_empty_log(self):
        self.award.duplicate_rule = 'daily_band_mode'
        self.award.save()
        self.add(self.a, 10)
        for key in ('operator', 'date_from', 'date_to'):
            response = self.client.get(self.url, {key: 'invalid'})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.context['qso_count'], 0)

    def test_points_group_submodes_without_rewriting_log(self):
        from .diploma_settings import DEFAULT_RATES

        modes = ['SSB', 'USB', 'LSB', 'CW', 'CWR', 'PSK31', 'BPSK63', 'FT4', 'FT8']
        for hour, mode in enumerate(modes):
            self.add(self.a, hour, mode=mode)
        self.add(self.b, 10, day=2, mode='USB')
        self.award.duplicate_rule = 'daily_band_mode'
        self.assertEqual(QSO.activity_duplicates(self.award).count(), 0)
        self.award.diploma_rates = DEFAULT_RATES
        self.assertCountEqual(
            QSO.activity_duplicates(self.award).values_list('mode', flat=True),
            ['USB', 'LSB', 'CWR', 'BPSK63'],
        )
        self.award.duplicate_rule = 'band_mode'
        self.assertEqual(QSO.activity_duplicates(self.award).count(), 5)
        self.award.group_scoring_modes = False
        self.assertEqual(QSO.activity_duplicates(self.award).count(), 1)

    def test_once_cannot_make_diploma_impossible(self):
        from .forms import AwardForm
        from .diploma_settings import SettingsForm

        for fields in [
            dict(minimum=3),
            dict(rules={'need_CW': True, 'need_FM': True}),
            dict(points=11, rules={'system': 'shared'}),
        ]:
            award = Award.objects.get(pk=self.award.pk)
            award.diploma_rates = {'CW': 10} if 'points' in fields else {}
            item = award.diplomas.create(name='Bronce', **fields)
            settings = SettingsForm(dict(method='qso', duplicate_rule='once'), award, [item])
            if award.diploma_rates:
                settings = SettingsForm(
                    dict(
                        method='points',
                        duplicate_rule='once',
                        **{'rate_' + field.label: 10 for field in settings.rates},
                    ),
                    award,
                    [item],
                )
            self.assertIn('solo admite', str(settings.errors))
            form = AwardForm(dict(name=award.name, duplicate_rule='once'), instance=award)
            self.assertIn('duplicate_rule', form.errors)
            item.delete()

    def test_log_query_budget(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        self.award.duplicate_rule = 'daily_band_mode'
        self.award.save()
        self.add(self.a, 10)
        self.add(self.b, 11)
        for status, total, duplicates in [('', 2, 1), ('valid', 1, 0), ('duplicate', 1, 1)]:
            with CaptureQueriesContext(connection) as queries:
                page = self.client.get(self.url, {'qso_status': status})
            self.assertEqual(page.context['qso_count'], total)
            self.assertEqual(page.context['duplicate_count'], duplicates)
            self.assertEqual(page.context['charts']['bands'][0]['count'], total)
            windows = sum(q['sql'].upper().count('ROW_NUMBER(') for q in queries)
            self.assertLessEqual(windows, 3)

    def test_summary_covers_all_pages_but_respects_operator_scope(self):
        for index in range(52):
            self.add(self.a, 10, call=f'EA2X{index}')
        self.add(self.b, 11, call='EA2X0')
        page = self.client.get(self.url, {'page': 2})
        self.assertEqual(len(page.context['page']), 3)
        self.assertEqual(page.context['qso_count'], 53)
        self.assertEqual(page.context['unique_count'], 52)
        self.assertEqual(page.context['qso_chart_data']['dates'][0]['cumulative'], 53)
        self.client.force_login(self.b)
        page = self.client.get(self.url)
        self.assertEqual(page.context['qso_count'], 53)
        self.assertEqual(page.context['charts']['hours'][10]['count'], 52)
        mine = self.client.get(self.url, {'operator': self.b.pk})
        self.assertEqual(mine.context['qso_count'], 1)

    def test_one_ranking_across_pages_and_status_filters(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        self.award.duplicate_rule = 'once'
        self.award.save()
        for i in range(52):
            self.add(self.a, i % 24, day=i // 24 + 1)
        for status, total, flags in [
            ('', 52, [True, False]),
            ('duplicate', 51, [True]),
            ('valid', 1, [False]),
        ]:
            with CaptureQueriesContext(connection) as queries:
                response = self.client.get(self.url, {'page': 2, 'qso_status': status})
            page = response.context['qsos']
            self.assertEqual(page.paginator.count, total)
            self.assertEqual([row.is_duplicate for row in page], flags)
            self.assertEqual(sum('ROW_NUMBER()' in q['sql'].upper() for q in queries), 1)
