import json
from io import BytesIO
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from PIL import Image

from . import diploma_layout, qsl_layout
from .design_layers import overlay, validate_layers
from .models import Award, Operator, Diploma, QSLCard
from .qsl_render import draw_card

BOX = dict(
    face='front', kind='rect', x=180, y=160, w=160, h=80, angle=0, opacity=100, color='#ff0000'
)
TEXT = dict(BOX, kind='text', text='{call}\n{station}', font='sans', size=30)


class DesignLayerTests(TestCase):
    def setUp(self):
        self.award = Award.objects.create(name='EG40RKV')
        self.user = Operator.objects.create_user(username='EA1TEST')
        self.award.managers.add(self.user)
        self.client.force_login(self.user)
        self.url = reverse('qsl-design', args=[self.award.pk])
        self.card = QSLCard.objects.create(award=self.award)
        self.data = dict(
            qsl_layout.defaults(self.card), editor=1, horizontal=30, vertical=20, action='save'
        )

    def test_faces_and_reuse(self):
        layers = [BOX, dict(BOX, face='back', color='#00ff00', locked=True)]
        response = self.client.post(self.url, dict(self.data, overlays=json.dumps(layers)))
        self.assertEqual(response.status_code, 302)
        self.card.refresh_from_db()
        self.assertTrue(self.card.layout['overlays'][1]['locked'])
        for fmt, channel in [('FRONT', 0), ('JPEG', 1)]:
            data = draw_card(self.card, 'EA1TEST', [], 1, 1, fmt)
            self.assertGreater(Image.open(BytesIO(data)).getpixel((180, 160))[channel], 245)
        self.client.post(
            self.url, {'action': 'duplicate', 'new-title': 'Final', 'new-starts': '2026-06-30'}
        )
        self.assertEqual(
            self.award.qsl_cards.exclude(pk=self.card.pk).get().layout, self.card.layout
        )
        self.client.post(self.url, self.data)
        self.card.refresh_from_db()
        self.assertIn('overlays', self.card.layout)
        self.client.post(self.url, dict(self.data, overlays='[]'))
        self.card.refresh_from_db()
        self.assertNotIn('overlays', self.card.layout)

    def test_unsafe_data_rejected(self):
        for bad in [
            dict(BOX, kind='image', src='https://invalid.local/'),
            dict(TEXT, font='../a'),
            dict(TEXT, face='diploma'),
            dict(BOX, w=999999),
            dict(BOX, kind='svg'),
        ]:
            response = self.client.post(self.url, dict(self.data, overlays=json.dumps([bad])))
            self.assertTrue(response.context['layout'].errors)
        self.card.refresh_from_db()
        self.assertFalse(self.card.layout)
        self.award.managers.clear()
        self.assertEqual(
            self.client.post(
                self.url, dict(action='overlay', overlays=json.dumps([TEXT]))
            ).status_code,
            403,
        )

    def test_alpha_rotation_and_order(self):
        src = qsl_layout.data_uri(Image.new('RGBA', (60, 30), (0, 0, 255, 255)))
        layout = {
            'overlays': validate_layers(
                json.dumps([BOX, dict(BOX, kind='image', src=src, angle=90, opacity=50)]), False
            )
        }
        page = overlay(Image.new('RGB', (400, 400)), layout, 'front', {})
        self.assertIn(page.getpixel((180, 160))[2], (127, 128))
        self.assertEqual(page.getpixel((115, 160)), (255, 0, 0))
        self.assertGreater(page.getpixel((180, 100))[2], 120)

    def test_diploma_fields(self):
        category = Diploma.objects.create(award=self.award, name='Oro')
        url = reverse('diploma-edit', args=[self.award.pk, category.pk])
        layers = json.dumps([dict(TEXT, face='diploma', text='{serial} {points} {total}')])
        data = dict(
            diploma_layout.defaults(category),
            editor=1,
            name='Oro',
            minimum=2,
            bands=2,
            modes=2,
            days=1,
            pairs=1,
            points=0,
            per_qso=1,
            per_day=0,
            per_pair=0,
            overlays=layers,
        )
        self.assertIn('src', self.client.post(url, dict(action='overlay', overlays=layers)).json())
        with patch('coordination.design_layers.ImageDraw.ImageDraw.multiline_text') as draw:
            self.assertEqual(
                self.client.post(url, dict(data, action='preview'))['Content-Type'],
                'application/pdf',
            )
            self.assertEqual(draw.call_args.args[1], '00000 85 12')
        self.assertEqual(self.client.post(url, dict(data, action='save')).status_code, 302)
        category.refresh_from_db()
        self.assertIn('overlays', category.layout)
