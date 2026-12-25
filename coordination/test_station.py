from django.test import TestCase
from django.urls import reverse

from .models import Award, Operator
from .services import reserve


class StationTests(TestCase):
    def setUp(self):
        self.user = Operator.objects.create_user(username='EA1ABC')
        self.award = Award.objects.create(name='EG1A')
        self.other = Award.objects.create(name='EG1B')
        self.client.force_login(self.user)

    def test_matrix_live_and_initial(self):
        reserve(self.user, self.award.pk, '20m', 'SSB')
        args = [self.award.pk]
        response = self.client.get(reverse('award', args=args))
        self.assertContains(response, 'id="award-select"', count=1)
        self.assertNotContains(response, reverse('control'))
        live = self.client.get(reverse('activity-state', args=args)).json()['html']
        for html in (response.content.decode(), live):
            self.assertEqual(html.count('<td class="'), 90)
            self.assertEqual(html.count('occupied own-slot'), 1)
            self.assertIn('data-start=', html)
        self.client.force_login(Operator.objects.create_user(username='EA2ABC'))
        self.assertNotContains(self.client.get(reverse('award', args=args)), 'own-slot')

    def test_log_switch_keeps_section_and_selected_award(self):
        page = self.client.get(reverse('qso-log', args=[self.other.pk]))
        self.assertContains(page, 'value="' + reverse('qso-log', args=[self.award.pk]) + '"')
        self.assertContains(
            self.client.get(reverse('announcements')), reverse('statistics', args=[self.other.pk])
        )
