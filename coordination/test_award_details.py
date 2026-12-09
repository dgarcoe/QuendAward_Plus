from io import BytesIO
from PIL import Image
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from .models import Award, AwardImage, Operator, Reservation
from .forms import AwardForm
from .services import reserve, release
from .award_media import MAX_IMAGE_BYTES, validate_image


def image_bytes(format='PNG', size=(40, 30)):
    stream = BytesIO()
    Image.new('RGB', size, 'blue').save(stream, format=format)
    return stream.getvalue()


class AwardDetailsTests(TestCase):
    def setUp(self):
        self.owner = Operator.objects.create_user(username='EA1OWNER')
        self.manager = Operator.objects.create_user(username='EA1MANAGER')
        self.admin = Operator.objects.create_user(username='EA1ADMIN', is_coordinator=True)
        self.award = Award.objects.create(name='EG1DETAIL')
        self.award.managers.add(self.manager)
        self.url = reverse('manage-award', args=[self.award.pk])
        self.data = {'name': self.award.name, 'is_active': 'on',
                     'allowed_bands': ['20m', '40m'], 'allowed_modes': ['SSB', 'CW'],
                     'qrz_link': 'https://www.qrz.com/db/EG1DETAIL'}

    def test_manager_cannot_release_another_but_can_edit_details(self):
        row = reserve(self.owner, self.award.pk, '20m', 'SSB')
        self.client.force_login(self.manager)
        for path in [reverse('award', args=[self.award.pk]), reverse('activity-state', args=[self.award.pk])]:
            self.assertNotContains(self.client.get(path), 'Liberar 20m SSB de EA1OWNER')
        url = reverse('release', args=[row.pk])
        self.assertEqual(self.client.post(url).status_code, 403)
        self.assertEqual(self.client.post(url, {'confirmed':'1'}).status_code, 403)
        row.refresh_from_db()
        self.assertIsNone(row.ended_at)
        response = self.client.post(self.url, {**self.data, 'managers':[self.owner.pk]})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(list(self.award.managers.all()), [self.manager])
        self.award.refresh_from_db()
        self.assertEqual(self.award.qrz_link, self.data['qrz_link'])
        self.assertEqual(self.client.get(reverse('manage-awards')).status_code, 403)

    def test_owner_admin_and_technical_admin_can_release(self):
        for actor in [self.owner, self.admin, Operator.objects.create_user(username='EA1ROOT', is_superuser=True)]:
            row = reserve(self.owner, self.award.pk, '20m', 'SSB')
            self.client.force_login(actor)
            self.assertContains(self.client.get(reverse('award', args=[self.award.pk])), 'Liberar 20m SSB de EA1OWNER')
            self.client.post(reverse('release', args=[row.pk]), {'confirmed':'1'})
            row.refresh_from_db()
            self.assertIsNotNone(row.ended_at)
            self.assertEqual(row.released_by, actor)

    def test_live_snapshot_changes_after_admin_role_revoked(self):
        reserve(self.owner, self.award.pk, '20m', 'SSB')
        self.award.managers.add(self.admin)
        self.client.force_login(self.admin)
        url = reverse('activity-state', args=[self.award.pk])
        before = self.client.get(url).json()
        Operator.objects.filter(pk=self.admin.pk).update(is_coordinator=False)
        after = self.client.get(url, {'revision':before['revision']}).json()
        self.assertNotEqual(before['revision'], after['revision'])
        self.assertNotIn('Liberar 20m SSB de EA1OWNER', after['html'])

    def test_upload_replace_remove_and_preserve_image_on_invalid_form(self):
        self.client.force_login(self.manager)
        png = image_bytes()
        response = self.client.post(self.url, {**self.data, 'image':SimpleUploadedFile('photo.png', png)})
        self.assertEqual(response.status_code, 302)
        url = reverse('award-image', args=[self.award.pk])
        response = self.client.get(url)
        self.assertEqual(response.content, png)
        self.assertEqual(response['Content-Type'], 'image/png')
        self.assertIn('no-store', response['Cache-Control'])
        self.assertContains(self.client.get(self.url), 'Imagen actual')
        response = self.client.post(self.url, {**self.data, 'end_date':'2026-01-01', 'start_date':'2026-02-01',
            'image':SimpleUploadedFile('wrong.png', b'invalid')})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get(url).content, png)
        jpg = image_bytes('JPEG')
        self.client.post(self.url, {**self.data, 'image':SimpleUploadedFile('photo.jpg',jpg)})
        self.assertEqual(self.client.get(url).content, jpg)
        self.client.post(self.url, {**self.data, 'remove_image':'on'})
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_restricted_image_access_rechecked_and_anonymous_denied(self):
        AwardImage.objects.create(award=self.award, data=image_bytes(), content_type='image/png')
        self.award.is_restricted = True
        self.award.save()
        url = reverse('award-image', args=[self.award.pk])
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.award.members.add(self.owner)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.award.members.remove(self.owner)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_checkbox_roundtrip_all_default_and_compatibility(self):
        self.client.force_login(self.manager)
        self.client.post(self.url, self.data)
        response = self.client.get(self.url)
        self.assertEqual(response.context['form']['allowed_bands'].value(), ['20m','40m'])
        self.assertContains(response, 'type="checkbox" name="allowed_bands"')
        invalid = AwardForm({**self.data, 'allowed_bands':['30m'], 'allowed_modes':['FM']}, instance=self.award)
        self.assertFalse(invalid.is_valid())
        self.assertIn('__all__', invalid.errors)
        invalid = AwardForm({**self.data, 'allowed_bands':['BAD']}, instance=self.award)
        self.assertFalse(invalid.is_valid())
        self.client.post(self.url, {**self.data, 'allowed_bands':[], 'allowed_modes':[]})
        self.award.refresh_from_db()
        self.assertTrue(self.award.allows('15m','CW'))

    def test_configuration_change_keeps_active_reservation_releasable(self):
        row = reserve(self.owner, self.award.pk, '20m', 'SSB')
        self.client.force_login(self.manager)
        url = reverse('activity-state', args=[self.award.pk])
        before = self.client.get(url).json()
        self.client.post(self.url, {**self.data, 'allowed_bands':['40m'], 'allowed_modes':['CW']})
        after = self.client.get(url, {'revision':before['revision']}).json()
        self.assertIn('html', after)
        with self.assertRaises(ValidationError):
            reserve(self.owner, self.award.pk, '20m', 'CW')
        row.refresh_from_db()
        self.assertIsNone(row.ended_at)
        release(self.owner, row.pk)
        self.client.force_login(self.owner)
        result = self.client.get(url).json()['html']
        self.assertNotIn('Reservar 20m SSB', result)
        self.assertIn('Reservar 40m CW', result)

    def test_invalid_images_size_and_qrz_rejected_without_writes(self):
        self.client.force_login(self.admin)
        for data in [b'<svg onload="alert(1)"></svg>', b'a' * (MAX_IMAGE_BYTES + 1)]:
            response = self.client.post(self.url, {**self.data,'image':SimpleUploadedFile('fake.png',data)})
            self.assertEqual(response.status_code,200)
            self.assertIn('image', response.context['form'].errors)
        for url in ['javascript:alert(1)', 'https://qrz.com.evil.example/db/TEST', 'https://user@qrz.com/db/TEST']:
            form = AwardForm({**self.data, 'qrz_link':url},instance=self.award)
            self.assertFalse(form.is_valid())
            self.assertIn('qrz_link', form.errors)
        self.assertFalse(AwardImage.objects.exists())
        for format, mime in [('JPEG','image/jpeg'),('PNG','image/png'),('GIF','image/gif')]:
            self.assertEqual(validate_image(image_bytes(format)), mime)

    def test_unprivileged_user_cannot_change_details_or_image(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.post(self.url, {**self.data, 'image':SimpleUploadedFile('photo.png',image_bytes())}).status_code,403)
        self.assertFalse(AwardImage.objects.exists())
