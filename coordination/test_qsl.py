from datetime import date, time
from io import BytesIO
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from .models import Award, Operator, QSO, QSLCard


class QSLTests(TestCase):
    def setUp(self):
        self.award = Award.objects.create(name='EG40RKV', is_restricted=True)
        self.user = Operator.objects.create_user(username='EA1ADMIN')
        self.url = reverse('qsl-design', args=[self.award.pk])
        self.card = QSLCard.objects.create(award=self.award)
        self.link = reverse('qsl-callsign', args=[self.award.name])
        self.query = dict(call='ea1abc/p', day='2026-12-01')
        self.data = dict(horizontal=10, vertical=50, enabled='on', action='save')

    def add(self, hour=12, day=1):
        QSO.objects.create(operator=self.user, award=self.award, call='EA1ABC/P',
            qso_date=date(2026, 12, day), time_on=time(hour), band='20m', mode='SSB',
            rst_sent='59', name='private name', comment='private comment', batch_id=uuid4())

    def publish(self):
        self.card.enabled = True
        self.card.save()

    def test_manager_preview_and_publish(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(self.url, self.data).status_code, 403)
        self.award.managers.add(self.user)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        img = BytesIO()
        Image.new('RGB', (50, 30), 'red').save(img, 'PNG')
        data = dict(self.data, image=SimpleUploadedFile('x.png', img.getvalue()))
        response = self.client.post(self.url, dict(data, action='preview'))
        self.assertEqual(response['Content-Type'], 'image/jpeg')
        self.assertEqual(self.client.get(self.link).status_code, 404)
        data['image'] = SimpleUploadedFile('x.png', img.getvalue())
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        self.card.refresh_from_db()
        self.assertTrue(self.card.artwork)
        self.assertEqual(self.card.downloads, 0)
        self.assertContains(self.client.get(self.url), self.link)
        self.assertEqual(self.client.post(self.url, dict(self.data, enabled='')).status_code, 302)
        self.assertEqual(self.client.get(self.link).status_code, 404)

    def test_exact_lookup_and_downloads(self):
        self.add()
        self.assertEqual(self.client.post(self.link, self.query).status_code, 404)
        self.publish()
        for change in [dict(call='EA1ABC'), dict(day='2026-12-02')]:
            response = self.client.post(self.link, dict(self.query, format='PDF', **change))
            self.assertNotIn('Content-Disposition', response)
        response = self.client.post(self.link, self.query)
        self.assertContains(response, '12:00:00')
        self.assertNotContains(response, 'private')
        self.assertNotContains(response, self.user.username)
        pdf = self.client.post(self.link, dict(self.query, format='PDF'))
        self.assertTrue(pdf.content.startswith(b'%PDF'))
        jpeg = self.client.post(self.link, dict(self.query, format='JPEG'))
        self.assertEqual(Image.open(BytesIO(jpeg.content)).size, (1650, 1050))
        self.card.refresh_from_db()
        self.assertEqual(self.card.downloads, 2)

    def test_duplicates_and_pages(self):
        self.publish()
        self.award.duplicate_rule = 'once'
        self.award.save()
        self.add(day=1)
        for hour in range(5):
            self.add(hour, 2)
        query = dict(self.query, day='2026-12-02')
        self.assertNotIn('Content-Disposition', self.client.post(self.link, dict(query, format='PDF')))
        self.card.include_duplicates = True
        self.card.save()
        page = self.client.post(self.link, dict(query, page=2))
        self.assertContains(page, '04:00:00')
        self.assertNotContains(page, '03:00:00')

    def test_editor_layers_preview_and_save(self):
        from .qsl_layout import defaults
        self.client.force_login(self.user)
        self.award.managers.add(self.user)
        self.assertFalse(self.client.get(self.url).context['form'].is_bound)
        data = dict(self.data, **defaults(self.card), editor='1')
        data.update(recipient_x=400, table_y=0, note_text='Grazas polo QSO!', note_y=950,
                    table_opacity=0, recipient_color='#00aabb')
        response = self.client.post(self.url, dict(data, action='layers'))
        self.assertEqual(set(response.json()), {'recipient', 'table', 'note'})
        self.card.refresh_from_db()
        self.assertFalse(self.card.enabled)
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        self.card.refresh_from_db()
        self.assertEqual(self.card.layout['table_y'], 0)
        self.assertEqual(self.card.layout['note_text'], data['note_text'])
        self.add()
        for fmt, prefix in [('JPEG', b'\xff\xd8'), ('PDF', b'%PDF')]:
            self.assertTrue(self.client.post(self.link, dict(self.query, format=fmt)).content.startswith(prefix))
        for bad in [dict(table_y=711), dict(note_color='blue'), dict(note_font='../a')]:
            response = self.client.post(self.url, dict(data, **bad))
            self.assertTrue(response.context['layout'].errors)

    def test_two_sided_card(self):
        self.award.managers.add(self.user)
        self.client.force_login(self.user)
        self.add()

        def upload(color):
            buf = BytesIO()
            Image.new('RGB', (110, 70), color).save(buf, 'PNG')
            return SimpleUploadedFile('card.png', buf.getvalue())

        preview = self.client.post(self.url, dict(self.data, action='preview_pdf', front=upload('red')))
        self.assertIn(b'/Count 2', preview.content)
        self.card.refresh_from_db()
        self.assertFalse(self.card.front_artwork)
        self.assertFalse(self.card.enabled)
        self.assertEqual(self.client.post(self.url, dict(self.data, front=upload('red'),
                                                        image=upload('blue'))).status_code, 302)
        self.client.logout()
        pdf = self.client.post(self.link, dict(self.query, format='PDF'))
        self.assertIn(b'/Count 2', pdf.content)
        for fmt, channel in [('FRONT', 0), ('JPEG', 2)]:
            jpg = self.client.post(self.link, dict(self.query, format=fmt))
            with Image.open(BytesIO(jpg.content)) as face:
                self.assertGreater(face.getpixel((0, 0))[channel], 245)
        missing = self.client.post(self.link, dict(self.query, call='EA1NONE', format='FRONT'))
        self.assertNotIn('Content-Disposition', missing)
        self.client.force_login(self.user)
        self.client.post(self.url, dict(self.data, reset_front='on'))
        self.card.refresh_from_db()
        self.assertFalse(self.card.front_artwork)
        self.assertTrue(self.card.artwork)
        self.assertContains(self.client.get(self.url), self.link)

    def test_public_aliases(self):
        old = reverse('qsl-public', args=[self.card.token])
        self.assertEqual(self.link, '/qsl/EG40RKV/')
        self.assertEqual(self.client.get(self.link).status_code, 404)
        self.publish()
        self.add()
        for url in (old, self.link, self.link.lower()):
            self.assertContains(self.client.get(url), 'EG40RKV')
            response = self.client.post(url, dict(self.query, format='PDF'))
            self.assertTrue(response.content.startswith(b'%PDF'))
        self.award.name = 'Eg40rkv/P'
        self.award.save()
        self.assertEqual(self.client.get(self.link).status_code, 404)
        self.assertEqual(self.client.get(old).status_code, 200)
        self.assertEqual(self.client.get('/qsl/EG40RKV/P/').status_code, 200)
        self.card.enabled = False
        self.card.save()
        for url in (old, '/qsl/EG40RKV/P/'):
            self.assertEqual(self.client.post(url, self.query).status_code, 404)

    def test_ambiguous_names_use_uuid(self):
        self.publish()
        self.award.managers.add(self.user)
        self.client.force_login(self.user)
        Award.objects.create(name=self.award.name.lower())
        self.assertEqual(self.client.get(self.link).status_code, 404)
        self.assertContains(self.client.get(self.url), reverse('qsl-public', args=[self.card.token]))

    def test_public_page_is_independent_of_operator_session(self):
        self.publish()
        self.add()
        self.user.is_coordinator = True
        self.user.save()
        self.client.force_login(self.user)
        for link in (self.link, reverse('qsl-public', args=[self.card.token])):
            for response in (self.client.get(link), self.client.post(link, self.query)):
                self.assertContains(response, 'QSL · EG40RKV')
                self.assertContains(response, 'language-picker')
                for private in (self.user.username, 'class="welcome"', 'class="tabs"',
                                'data-notifications-url', 'chat.js', reverse('control')):
                    self.assertNotContains(response, private)
        self.assertEqual(self.client.session['_auth_user_id'], str(self.user.pk))
        self.assertContains(self.client.get(self.url), self.user.username)

    def test_stats_are_private_and_grouped(self):
        self.card.downloads = 12
        self.publish()
        self.add()
        self.client.post(self.link, self.query)
        for fmt in ['PDF', 'PDF', 'FRONT', 'JPEG']:
            self.client.post(self.link, dict(self.query, format=fmt))
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.award.managers.add(self.user)
        stats = self.client.get(self.url).context['stats']
        self.assertEqual((stats['pdf'], stats['front'], stats['back']), (2, 1, 1))
        self.assertEqual((stats['legacy'], stats['recent'], stats['days'][0].total), (12, 4, 4))
        self.assertNotContains(self.client.get(self.link), 'qsl-stats')

    def test_copy_requires_both_permissions_and_save(self):
        other = Award.objects.create(name='EG1OTHER')
        img = BytesIO()
        Image.new('RGB', (110, 70), 'red').save(img, 'JPEG')
        src = QSLCard.objects.create(award=other, front_artwork=img.getvalue(), artwork=img.getvalue(),
                                     layout={'note_text': '73!'}, horizontal=71, public_title='Original',
                                     downloads=30, enabled=True, include_duplicates=True)
        self.client.force_login(self.user)
        self.award.managers.add(self.user)
        copy = dict(action='copy', source=src.pk)
        self.assertEqual(self.client.post(self.url, copy).status_code, 404)
        other.managers.add(self.user)
        self.assertEqual(self.client.post(self.url, copy).context['card'].horizontal, 71)
        self.card.refresh_from_db()
        self.assertEqual(self.card.horizontal, 50)
        data = dict(action='save', source=src.pk, horizontal=71, vertical=94)
        other.managers.remove(self.user)
        self.assertEqual(self.client.post(self.url, data).status_code, 404)
        other.managers.add(self.user)
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        token = self.card.token
        self.card.refresh_from_db()
        self.assertEqual(self.card.front_artwork, img.getvalue())
        self.assertEqual(self.card.artwork, img.getvalue())
        self.assertEqual(self.card.layout, src.layout)
        self.assertEqual(self.card.token, token)
        self.assertEqual(self.card.horizontal, 71)
        self.assertFalse(self.card.enabled or self.card.downloads or self.card.include_duplicates or self.card.public_title)

    def test_public_customization(self):
        self.award.managers.add(self.user)
        self.client.force_login(self.user)
        data = dict(self.data, public_title='40 aniversario', public_description='<script>bad()</script>')
        preview = self.client.post(self.url, dict(data, action='preview_public'))
        self.assertContains(preview, '40 aniversario')
        self.assertNotContains(preview, '<script>bad()')
        self.assertEqual(self.client.get(self.link).status_code, 404)
        img = BytesIO()
        Image.new('RGBA', (80, 80), 'red').save(img, 'PNG')
        self.client.post(self.url, dict(data, logo=SimpleUploadedFile('logo.png', img.getvalue())))
        self.client.logout()
        page = self.client.get(self.link)
        self.assertContains(page, 'data:image/png;base64,')
        self.assertContains(page, '40 aniversario')
        self.assertNotContains(page, '<script>bad()')

    def test_design_sections_and_public_status(self):
        self.award.managers.add(self.user)
        self.client.force_login(self.user)
        page = self.client.get(self.url)
        for section in ('front', 'back', 'public'):
            self.assertContains(page, f'aria-controls="qsl-{section}"', count=1)
            self.assertContains(page, f'<section id="qsl-{section}"', count=1)
        self.assertContains(page, 'data-published="0"')
        self.assertContains(page, 'name="action" value="save"', count=1)
        self.assertContains(page, 'name="action" value="preview_pdf"', count=1)
        self.publish()
        page = self.client.get(self.url)
        self.assertContains(page, 'data-published="1"')
        self.assertContains(page, self.link)

    def test_front_upload_accepts_ten_mib_and_persists_after_reload(self):
        from .qsl_layout import defaults

        self.award.managers.add(self.user)
        self.client.force_login(self.user)
        buf = BytesIO()
        Image.new('RGB', (1760, 1120), 'red').save(buf, 'PNG', compress_level=0)
        raw = buf.getvalue()
        self.assertGreater(len(raw), 5 * 1024 * 1024)
        limit = 10 * 1024 * 1024
        data = dict(self.data, **defaults(self.card), editor='1')
        for length in (len(raw), limit):
            front = SimpleUploadedFile('front.png', raw.ljust(length, b'\0'))
            result = self.client.post(self.url, dict(data, front=front))
            self.assertRedirects(result, self.url)
            page = self.client.get(self.url)
            self.assertContains(page, 'hasta 10 MB')
            thumbnail = self.client.get(page.context['front'])
            with Image.open(BytesIO(thumbnail.content)) as image:
                self.assertGreater(image.getpixel((550, 350))[0], 245)
        self.card.refresh_from_db()
        saved = self.card.front_artwork
        self.assertTrue(saved)
        for field, mb in [('front', 10), ('image', 5), ('logo', 5)]:
            file = SimpleUploadedFile('large.png', raw.ljust(mb * 1024 * 1024 + 1, b'\0'))
            response = self.client.post(self.url, {**data, field: file})
            self.assertIn(field, response.context['form'].errors)
            self.assertContains(response, f'como máximo {mb} MB')
        self.card.refresh_from_db()
        self.assertEqual(self.card.front_artwork, saved)
