from django.test import TestCase, Client
from django.urls import reverse
from .models import Operator, Award, Announcement, AnnouncementRead


class AnnouncementTests(TestCase):
    def setUp(self):
        self.user = Operator.objects.create_user(username='EA1READER', password='old-password-387')
        self.admin = Operator.objects.create_user(username='EA1EDITOR', is_coordinator=True)
        self.row = Announcement.objects.create(title='Aviso', content='Contenido', created_by='EA1EDITOR')
        self.client.force_login(self.user)

    def test_only_admin_can_publish_manage_and_change_status(self):
        award = Award.objects.create(name='EG1MANAGED')
        award.managers.add(self.user)
        self.assertEqual(self.client.get(reverse('announcement-manage')).status_code, 403)
        self.assertEqual(self.client.post(reverse('announcement-manage'), {'title':'Otro','content':'Texto'}).status_code, 403)
        url = reverse('announcement-action', args=[self.row.pk, 'deactivate'])
        self.assertEqual(self.client.post(url).status_code, 403)
        self.client.force_login(self.admin)
        response = self.client.post(reverse('announcement-manage'), {'title':'Otro','content':'Texto','created_by':'FORGED'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Announcement.objects.get(title='Otro').created_by, self.admin.username)
        self.client.post(url)
        self.client.force_login(self.user)
        self.assertNotContains(self.client.get(reverse('announcements')), 'Contenido')
        self.assertEqual(self.client.post(reverse('announcement-read', args=[self.row.pk])).status_code, 404)

    def test_read_state_is_per_user_idempotent_and_get_is_read_only(self):
        self.assertContains(self.client.get(reverse('announcements')), 'Marcar como leído')
        self.assertFalse(AnnouncementRead.objects.exists())
        url = reverse('announcement-read', args=[self.row.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.post(url)
        self.client.post(url)
        self.assertEqual(AnnouncementRead.objects.count(), 1)
        self.assertEqual(self.client.get(reverse('notifications')).json()['unread'], 0)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('notifications')).json()['unread'], 1)

    def test_read_all_only_active_and_reactivation_preserves_reads(self):
        inactive = Announcement.objects.create(title='Inactivo', content='Oculto', created_by='ADMIN', is_active=False)
        self.client.post(reverse('announcement-read-all'))
        self.assertEqual(list(AnnouncementRead.objects.values_list('announcement_id', flat=True)), [self.row.pk])
        self.client.force_login(self.admin)
        self.client.post(reverse('announcement-action', args=[self.row.pk,'deactivate']))
        self.client.post(reverse('announcement-action', args=[self.row.pk,'activate']))
        self.client.post(reverse('announcement-action', args=[inactive.pk,'activate']))
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('notifications')).json()['unread'], 1)

    def test_delete_requires_confirmation_and_cascades_reads(self):
        self.client.post(reverse('announcement-read', args=[self.row.pk]))
        self.client.force_login(self.admin)
        url = reverse('announcement-action', args=[self.row.pk,'delete'])
        self.assertContains(self.client.post(url), 'Eliminar anuncio')
        self.assertTrue(Announcement.objects.exists())
        self.client.post(url, {'confirmed':'1'})
        self.assertFalse(Announcement.objects.exists())
        self.assertFalse(AnnouncementRead.objects.exists())

    def test_escape_content_validate_lengths_and_csrf(self):
        self.row.content = '<script>alert(1)</script>'
        self.row.save()
        response = self.client.get(reverse('announcements'))
        self.assertContains(response, '&lt;script&gt;')
        self.assertNotContains(response, '<script>alert(1)</script>')
        self.client.force_login(self.admin)
        response = self.client.post(reverse('announcement-manage'), {'title':'x'*201, 'content':'x'*2001})
        self.assertEqual(set(response.context['form'].errors), {'title','content'})
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(reverse('announcement-read-all')).status_code, 403)
        self.user.is_active = False
        self.user.save()
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('notifications')).status_code, 302)

    def test_password_change_checks_old_password_and_preserves_current_session(self):
        other = Client()
        other.force_login(self.user)
        url = reverse('settings')
        data = {'old_password':'wrong','new_password1':'safe-new-secret-384','new_password2':'safe-new-secret-384'}
        self.assertEqual(self.client.post(url, data).status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('old-password-387'))
        data['old_password'] = 'old-password-387'
        self.assertRedirects(self.client.post(url,data), url + '#security')
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(data['new_password1']))
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(other.get(url).status_code, 302)

    def test_selected_award_survives_global_tabs_but_access_is_rechecked(self):
        award = Award.objects.create(name='EG1SELECTED')
        self.client.get(reverse('award', args=[award.pk]))
        self.assertContains(self.client.get(reverse('announcements')), reverse('statistics', args=[award.pk]))
        award.is_restricted = True
        award.save()
        self.assertNotContains(self.client.get(reverse('announcements')), reverse('statistics', args=[award.pk]))
