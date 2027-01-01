from datetime import date
from io import BytesIO
from uuid import uuid4

from django.test import TestCase
from django.urls import reverse
from PIL import Image

from .models import Award, Diploma, Operator, QSO, QSLCard


class PublicResultsTests(TestCase):
    def setUp(self):
        award = Award.objects.create(name='EG1TEST')
        operator = Operator.objects.create(username='EA1ABC')
        self.card = QSLCard.objects.create(award=award, enabled=True, public_title='Vigo')
        Diploma.objects.create(award=award, name='Bronce', enabled=True)
        QSO.objects.create(award=award, operator=operator, call='EA1XYZ', band='20m',
                           mode='SSB', batch_id=uuid4(), qso_date=date(2026, 12, 31), time_on='12:30')
        self.lookup = {'call':'EA1XYZ', 'day':'2026-12-31'}
        self.url = reverse('qsl-callsign', args=[award.name])

    def test_preview_requires_matching_date_and_does_not_count_as_download(self):
        params = dict(self.lookup, format='PREVIEW', design=str(self.card.pk))
        denied = self.client.post(self.url, dict(params, day='2026-12-30'))
        self.assertNotEqual(denied['Content-Type'], 'image/jpeg')
        result = self.client.post(self.url, params)
        self.assertEqual(result['Content-Type'], 'image/jpeg')
        self.assertEqual(Image.open(BytesIO(result.content)).size, (792,1020))
        self.assertFalse(self.card.daily_downloads.exists())

    def test_switch_and_progress(self):
        url = reverse('diploma-public', args=['EG1TEST'])
        self.assertContains(self.client.post(self.url, self.lookup), f'action="{url}"')
        response = self.client.post(url, self.lookup)
        self.assertContains(response, f'action="{self.url}"')
        self.assertContains(response, 'Vigo')
        self.assertContains(response, 'progress-strip')
        self.assertContains(response, 'name="download"')

    def test_gallery_only_previews_published_categories_without_issuing(self):
        from django.core.cache import cache
        from unittest.mock import patch
        url = reverse('diploma-public', args=['EG1TEST'])
        category = self.card.award.diplomas.get()
        cache.delete(f'diploma-sample-v1:{category.award_id}:{category.pk}')
        page = self.client.get(url)
        self.assertContains(page, f'?sample={category.pk}')
        self.assertNotContains(page, 'name="person"')
        response = self.client.get(url, {'sample': category.pk})
        self.assertEqual(response['Content-Type'], 'image/jpeg')
        self.assertLessEqual(Image.open(BytesIO(response.content)).width, 560)
        with patch('coordination.documents.gallery.compose_page') as compose:
            self.assertEqual(self.client.get(url, {'sample': category.pk}).content, response.content)
            compose.assert_not_called()
        self.assertFalse(category.issues.exists())
        category.enabled = False
        category.save()
        self.assertEqual(self.client.get(url, {'sample': category.pk}).status_code, 404)

    def test_participant_grid_and_pending_goal(self):
        award = self.card.award
        award.duplicate_rule = 'band_mode'
        award.save()
        silver = Diploma.objects.create(award=award, enabled=True, name='Plata', minimum=2)
        qso = award.qsos.get()
        qso.pk = None
        qso.time_on = '12:40'
        qso.save()
        url = reverse('diploma-public', args=[award.name])
        page = self.client.post(url, self.lookup)
        self.assertEqual(page.context['totals']['minimum'], 1)
        self.assertEqual(page.context['duplicate_total'], 1)
        self.assertEqual(page.context['next_category'], silver)
        grid = dict(page.context['participant_grid'])
        cell = grid['20m'][page.context['participant_modes'].index('SSB')]
        self.assertEqual((cell['count'], cell['duplicates']), (1, 1))
        self.assertContains(page, 'name="person"', count=1)
        failed = self.client.post(url, dict(self.lookup, day='2026-12-30'))
        self.assertNotContains(failed, 'name="download"')
        self.assertNotContains(failed, 'class="worked"')
        self.assertEqual(self.client.post(url, dict(self.lookup, download=silver.pk)).status_code, 403)

    def test_download_with_optional_name_keeps_serial(self):
        url = reverse('diploma-public', args=['EG1TEST'])
        category = self.card.award.diplomas.get()
        for person in ('', 'Ana López'):
            response = self.client.post(url, dict(self.lookup, download=category.pk, person=person))
            self.assertTrue(response.content.startswith(b'%PDF'))
        self.assertEqual(category.issues.get().downloads, 2)

    def test_scored_matrix_and_zone_restricted_goal(self):
        award = self.card.award
        award.diploma_rates = {'SSB': 5}
        award.save()
        award.diplomas.update(rules={'system': 'shared'}, points=10)
        Diploma.objects.create(award=award, enabled=True, name='DX', minimum=2, rules={'area': 'dx'})
        url = reverse('diploma-public', args=[award.name])
        page = self.client.post(url, self.lookup)
        self.assertEqual(page.context['next_category'].name, 'Bronce')
        self.assertEqual(page.context['total_points'], 5)
        grid = dict(page.context['participant_grid'])
        self.assertEqual(grid['20m'][page.context['participant_modes'].index('SSB')]['points'], 5)
        self.assertNotContains(page, 'name="download"')

    def test_optional_club_website(self):
        from .forms import AwardForm

        award = self.card.award
        url = reverse('diploma-public', args=[award.name])
        link = 'https://ea1rkv.com/es/actividades/eg1test/'
        data = dict(name=award.name, is_active=True, qrz_link='https://www.qrz.com/db/EG1TEST')
        for value in (link, ''):
            form = AwardForm(dict(data, activity_url=value), instance=award)
            self.assertTrue(form.is_valid(), form.errors)
            form.save()
            page = self.client.get(url)
            self.assertContains(page, data['qrz_link'])
            self.assertContains(page, f'href="{link}"', count=int(bool(value)))
        for invalid in ('javascript:alert(1)', 'ftp://example.org/', 'https://user:pass@example.org'):
            form = AwardForm(dict(data, activity_url=invalid), instance=award)
            self.assertIn('activity_url', form.errors)

    def test_event_navigation_and_cumulative_qsl(self):
        award = self.card.award
        award.activity_url = 'https://ea1rkv.com/eg1test/'
        award.save()
        day = date(2026, 12, 31)
        QSLCard.objects.create(award=award, enabled=True, title='Special', starts=day,
                               ends=day, cumulative=True)
        other = reverse('diploma-public', args=[award.name])
        for url, destination in [(self.url, other), (other, self.url)]:
            initial = self.client.get(url)
            self.assertContains(initial, f'href="{destination}"')
            self.assertContains(initial, award.activity_url)
            self.assertNotContains(initial, 'class="qsl-faces"')
            page = self.client.post(url, self.lookup)
            self.assertContains(page, f'action="{destination}"')
            self.assertContains(page, 'value="2026-12-31"')
        result = self.client.post(self.url, self.lookup)
        self.assertEqual(result.context['confirmed'], 1)
        self.assertContains(result, 'class="qsl-faces"', count=2)
        failed = self.client.post(self.url, dict(self.lookup, day='2026-12-30'))
        self.assertNotContains(failed, 'class="qsl-faces"')

    def test_qsl_only_without_diplomas(self):
        self.card.award.diplomas.update(enabled=False)
        page = self.client.get(self.url)
        self.assertNotContains(page, 'class="event-nav"')
        self.assertContains(page, 'name="call"')
