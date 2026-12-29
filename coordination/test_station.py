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

    def test_account_menu_logout(self):
        page = self.client.get(reverse('award', args=[self.award.pk]))
        action = f'action="{reverse("logout")}"'
        self.assertContains(page, action, count=1)
        menu = page.content.decode().split('<details class="account-menu">')[1].split('</details>')[0]
        self.assertIn(self.user.username, menu)
        self.assertIn(f'href="{reverse("settings")}"', menu)
        self.assertIn(f'method="post" {action}', menu)
        self.assertIn('csrfmiddlewaretoken', menu)
        self.client.post(reverse('logout'))
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_brand_across_themes_and_login(self):
        from django.templatetags.static import static
        from django.contrib.staticfiles import finders

        self.assertTrue(finders.find('quendaward.svg'))
        mark = static('quendaward.svg')
        for theme in ('light', 'dark', 'auto'):
            self.user.preferences = {'theme': theme, 'collapsed': True, 'size': 'large'}
            self.user.save(update_fields=['preferences'])
            response = self.client.get(reverse('award', args=[self.award.pk]))
            self.assertContains(response, f'data-theme="{theme}"')
            self.assertContains(response, 'aria-label="QuendAward"')
            self.assertContains(response, mark, count=2)
        self.client.logout()
        self.assertContains(self.client.get(reverse('login')), mark, count=2)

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

    def test_chat_preserves_award_links_without_granting_management(self):
        self.client.get(reverse('award', args=[self.other.pk]))
        chat = self.client.get(reverse('chat-room', args=['general']))
        self.assertContains(chat, reverse('qso-log', args=[self.other.pk]))
        self.assertNotContains(chat, reverse('manage-award', args=[self.other.pk]))

    def test_management_panels_and_role_scope(self):
        self.award.managers.add(self.user)
        args = [self.award.pk]
        page = self.client.get(reverse('manage-award', args=args))
        self.assertContains(page, 'name="members"')
        self.assertNotContains(page, 'name="managers"')
        self.assertContains(page, 'aria-label="20m SSB"')
        self.assertContains(page, 'id="award-select"', count=1)
        for route in ['qsl-design', 'diploma-manage', 'statistics', 'qso-log']:
            self.assertContains(page, reverse(route, args=args))
        self.assertContains(
            self.client.get(reverse('qsl-design', args=args)), 'class="tabs award-nav"'
        )
        self.user.is_coordinator = True
        self.user.save()
        self.assertContains(self.client.get(reverse('manage-award', args=args)), 'name="managers"')
        self.assertContains(self.client.get(reverse('control')), 'data-find-user')

    def test_initial_revision_skips_rebuilding_unchanged_matrix(self):
        from unittest.mock import patch

        args = [self.award.pk]
        page = self.client.get(reverse('award', args=args))
        revision = page.context['matrix_revision']
        self.assertContains(page, f'data-revision="{revision}"')
        url = reverse('activity-state', args=args)
        with patch('coordination.web.activity.matrix_context') as build:
            self.assertEqual(
                self.client.get(url, {'revision': revision}).json(), {'revision': revision}
            )
            build.assert_not_called()
        reserve(self.user, self.award.pk, '20m', 'SSB')
        changed = self.client.get(url, {'revision': revision}).json()
        self.assertIn('csrfmiddlewaretoken', changed['html'])
        self.assertIn('own-slot', changed['html'])
        self.client.force_login(Operator.objects.create_user(username='EA2XYZ'))
        other = self.client.get(url, {'revision': changed['revision']}).json()
        self.assertNotIn('own-slot', other['html'])

    def test_creation_is_separate_from_save_and_access_has_its_own_row(self):
        url = reverse('manage-award', args=[self.award.pk])
        create = reverse('manage-awards') + '?new=1'
        self.award.managers.add(self.user)
        manager = self.client.get(url)
        self.assertNotContains(manager, 'class="new-callsign"')
        self.assertNotContains(manager, 'field operator-column')
        self.assertEqual(self.client.get(create).status_code, 403)

        self.user.is_coordinator = True
        self.user.save()
        page = self.client.get(url)
        html = page.content.decode()
        self.assertContains(page, f'class="new-callsign" href="{create}"', count=1)
        self.assertLess(html.index('class="new-callsign"'), html.index('class="management-form"'))
        self.assertContains(page, 'class="field operator-column"', count=2)
        self.assertNotContains(page, 'data-field="is_restricted" class="field half"')
        self.assertContains(page, 'data-filter-options', count=2)
        new = self.client.get(create)
        self.assertNotContains(new, 'class="new-callsign"')
        self.assertContains(new, f'action="{create}"')
        self.assertContains(new, 'name="name"')
