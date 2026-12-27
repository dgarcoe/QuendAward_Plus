from datetime import date, time
from uuid import uuid4

from django.test import TestCase
from django.urls import reverse

from .models import Award, Operator, QSO, QSLCard


class PeriodTests(TestCase):
    def setUp(self):
        self.award = Award.objects.create(name='EG40RKV', duplicate_rule='none')
        self.user = Operator.objects.create_user(username='EA1TEST')
        self.award.managers.add(self.user)
        self.client.force_login(self.user)
        self.url = reverse('qsl-design', args=[self.award.pk])
        self.link = reverse('qsl-callsign', args=[self.award.name])
        self.general = QSLCard.objects.create(
            award=self.award, enabled=True, downloads=7, horizontal=17
        )
        self.params = {
            'action': 'duplicate',
            'new-title': 'Aniversario',
            'new-starts': '2026-06-23',
        }
        self.query = {'call': 'EA2ABC', 'day': '2026-06-23'}
        for day in (22, 23, 24):
            QSO.objects.create(
                operator=self.user,
                award=self.award,
                call='EA2ABC',
                qso_date=date(2026, 6, day),
                time_on=time(0),
                band='20m',
                mode='SSB',
                batch_id=uuid4(),
            )
        self.response = self.client.post(self.url, self.params)
        self.special = self.award.qsl_cards.get(starts__isnull=False)
        self.edit = self.url + f'?design={self.special.pk}'

    def publish(self):
        self.assertEqual(
            self.client.post(
                self.edit, dict(action='save', enabled='on', horizontal=20, vertical=80)
            ).status_code,
            302,
        )
        self.client.logout()

    def test_calendar(self):
        self.assertRedirects(self.response, self.edit)
        self.assertFalse(self.special.enabled)
        self.assertEqual(self.special.ends, self.special.starts)
        self.assertEqual(self.special.horizontal, 17)
        self.assertEqual(self.special.downloads, 0)
        self.assertContains(self.client.post(self.url, self.params), 'coincide')
        self.assertContains(
            self.client.post(self.url, {**self.params, 'new-ends': '2026-06-22'}), 'anterior'
        )
        self.assertEqual(
            self.client.post(
                self.edit,
                dict(
                    action='period',
                    title='Dos días',
                    starts='2026-06-23',
                    ends='2026-06-24',
                    cumulative='on',
                ),
            ).status_code,
            302,
        )
        self.assertContains(
            self.client.post(self.url, {**self.params, 'new-starts': '2026-06-24'}), 'coincide'
        )
        self.assertEqual(self.client.post(self.url, {'action': 'delete'}).status_code, 404)
        self.assertRedirects(self.client.post(self.edit, {'action': 'delete'}), self.url)
        self.assertEqual(self.award.qsl_cards.count(), 1)
        self.assertEqual(QSO.objects.count(), 3)

    def test_exclusive_and_download(self):
        self.assertNotContains(self.client.post(self.link, self.query), 'Aniversario')
        self.publish()
        groups = self.client.post(self.link, self.query).context['groups']
        self.assertEqual([[r.qso_date.day for r in page] for _, page in groups], [[22, 24], [23]])
        data = dict(self.query, design=self.special.pk, format='PDF')
        self.assertTrue(self.client.post(self.link, data).content.startswith(b'%PDF'))
        self.assertNotIn(
            'Content-Disposition', self.client.post(self.link, dict(data, day='2026-06-25'))
        )
        self.assertNotIn('Content-Disposition', self.client.post(self.link, dict(data, design=999)))
        self.special.refresh_from_db()
        self.assertEqual(self.special.downloads, 1)
        self.assertEqual(self.special.daily_downloads.get().pdf, 1)
        self.general.refresh_from_db()
        self.assertEqual(self.general.downloads, 7)
        self.assertEqual(self.general.horizontal, 17)

    def test_cumulative_and_duplicates(self):
        self.special.cumulative = True
        self.special.save()
        self.publish()
        groups = self.client.post(self.link, self.query).context['groups']
        self.assertEqual([len(page) for _, page in groups], [3, 1])
        self.award.duplicate_rule = 'once'
        self.award.save()
        self.assertFalse(self.client.post(self.link, self.query).context['groups'])
        self.special.refresh_from_db()
        self.special.include_duplicates = True
        self.special.save()
        groups = self.client.post(self.link, self.query).context['groups']
        self.assertEqual([len(page) for _, page in groups], [1, 1])

    def test_scope(self):
        self.award.managers.clear()
        self.assertEqual(self.client.post(self.edit, {'action': 'delete'}).status_code, 403)
        self.assertEqual(self.client.post(self.url, self.params).status_code, 403)
