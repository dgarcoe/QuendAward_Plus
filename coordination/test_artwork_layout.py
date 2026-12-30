from io import BytesIO
from types import SimpleNamespace
from django.test import SimpleTestCase
from PIL import Image

from . import diploma_layout, qsl_layout
from .qsl_render import draw_card


class BackgroundTests(SimpleTestCase):
    def setUp(self):
        buf = BytesIO()
        Image.new('RGB', (400, 100), 'red').save(buf, 'PNG')
        self.image = buf.getvalue()

    def test_fit_and_pan(self):
        style = dict(paper_bg_color='#00ff00')
        for fit, color in [('contain', (0,255,0)), ('cover', (255,0,0)),
                           ('stretch', (255,0,0)), ('solid', (0,255,0))]:
            page = diploma_layout.background(self.image, dict(style, paper_bg_fit=fit))
            self.assertEqual(page.getpixel((4,4)), color)
        page = diploma_layout.background(self.image, dict(style, paper_bg_zoom=50, paper_bg_x=25))
        self.assertEqual(page.getpixel((800,742)), (0,255,0))
        self.assertEqual(page.getpixel((1600,742)), (255,0,0))

    def test_independent_faces_and_pdf(self):
        card = SimpleNamespace(award=SimpleNamespace(name='EG40RKV'), horizontal=10, vertical=10,
                               front_artwork=self.image, artwork=self.image,
                               layout=dict(front_bg_fit='solid', front_bg_color='#00ff00', back_bg_fit='cover'))
        for fmt, channel in [('FRONT',1), ('JPEG',0)]:
            data = draw_card(card, 'EA1TEST', [], 1, 1, fmt)
            with Image.open(BytesIO(data)) as img:
                self.assertGreater(img.getpixel((5,5))[channel], 245)
        self.assertTrue(draw_card(card, 'EA1TEST', [], 1, 1, 'PDF').startswith(b'%PDF'))

    def test_form_roundtrip_and_limits(self):
        for cls in (qsl_layout.Layout, diploma_layout.Layout):
            form = cls()
            prefix = 'paper' if cls == diploma_layout.Layout else 'front'
            data = {k:v.initial for k,v in form.fields.items() if '_bg_' not in k}
            if prefix == 'front':
                data.update(qsl_layout.defaults(SimpleNamespace(horizontal=10, vertical=10, layout={})))
            legacy = cls(data)
            self.assertTrue(legacy.is_valid(), legacy.errors)
            self.assertEqual(legacy.cleaned_data[prefix+'_bg_zoom'],100)
            saved = dict(legacy.cleaned_data)
            saved[prefix+'_bg_zoom'] = 175
            bound = cls(saved)
            self.assertTrue(bound.is_valid(), bound.errors)
            self.assertEqual(cls(initial=bound.cleaned_data)[prefix+'_bg_zoom'].value(),175)
            for key, value in [('color','red'), ('zoom',501), ('x',101), ('fit','oops')]:
                self.assertIn(prefix+'_bg_'+key, cls({**saved,prefix+'_bg_'+key:value}).errors)
