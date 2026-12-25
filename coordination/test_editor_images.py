from io import BytesIO

from django.test import TestCase
from django.urls import reverse
from PIL import Image

from .editor_images import image_url
from .models import Award, Diploma, Operator, QSLCard


def jpeg(color):
    data = BytesIO()
    Image.new('RGB', (120, 80), color).save(data, 'JPEG')
    return data.getvalue()


class EditorImagesTests(TestCase):
    def setUp(self):
        self.manager = Operator.objects.create_user(username='EA1TEST')
        self.award = Award.objects.create(name='EG40RKV')
        self.award.managers.add(self.manager)
        self.client.force_login(self.manager)
        self.card = QSLCard.objects.create(
            award=self.award, artwork=jpeg('green'), front_artwork=jpeg('blue')
        )
        self.diploma = Diploma.objects.create(award=self.award, name='Oro', artwork=jpeg('red'))

    def test_editors_reference_private_thumbnails(self):
        for view, args, field, kind, category, size in [
            ('qsl-design', [], 'background', 'back', 0, (1100, 700)),
            ('qsl-design', [], 'front', 'front', 0, (1100, 700)),
            ('diploma-edit', [self.diploma.pk], 'art', 'diploma', self.diploma.pk, (1120, 792)),
        ]:
            page = self.client.get(reverse(view, args=[self.award.pk, *args]))
            self.assertNotContains(page, 'data:image/jpeg;base64,')
            url = image_url(self.award, kind, category)
            self.assertEqual(page.context[field], url)
            response = self.client.get(url)
            self.assertIn('private', response['Cache-Control'])
            self.assertIn('no-cache', response['Cache-Control'])
            with Image.open(BytesIO(response.content)) as image:
                self.assertEqual(image.size, size)

    def test_revalidate_content_and_permissions(self):
        url = image_url(self.award, 'back')
        headers = {'HTTP_IF_NONE_MATCH': self.client.get(url)['ETag']}
        self.assertEqual(self.client.get(url, **headers).status_code, 304)
        self.card.artwork = jpeg('yellow')
        self.card.save()
        changed = self.client.get(url, **headers)
        self.assertEqual(changed.status_code, 200)
        self.assertNotEqual(changed['ETag'], headers['HTTP_IF_NONE_MATCH'])
        self.award.managers.remove(self.manager)
        self.assertEqual(self.client.get(url, HTTP_IF_NONE_MATCH=changed['ETag']).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_category_must_belong_to_award(self):
        other = Award.objects.create(name='EG1RKV')
        other.managers.add(self.manager)
        url = image_url(other, 'diploma', self.diploma.pk)
        self.assertEqual(self.client.get(url).status_code, 404)
