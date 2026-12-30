from datetime import datetime, timezone
from types import SimpleNamespace
from django.test import SimpleTestCase
from PIL import ImageChops

from .diploma_layout import BLOCKS, Layout, defaults, layers, background
from .diploma_render import compose_page, render_pdf


class DiplomaFieldTests(SimpleTestCase):
    def setUp(self):
        self.category = SimpleNamespace(layout={}, artwork=b'', name='Oro',
                                        award=SimpleNamespace(name='EG40RKV'))
        self.issue = SimpleNamespace(call='EA1RFI', serial=1, issued_at=datetime.now(timezone.utc))
        self.data = defaults(self.category)

    def test_legacy_form(self):
        old = {k:v for k,v in self.data.items() if not k.endswith(('_visible','_width','_height'))}
        form = Layout(old)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data, self.data)

    def test_only_recipient(self):
        data = {k:v for k,v in self.data.items() if not k.endswith('_visible')}
        form = Layout(dict(data, recipient_visible='on', recipient_x=1700, recipient_y=1385,
                           recipient_width=400, recipient_height=100, divider=False))
        self.assertTrue(form.is_valid(), form.errors)
        self.category.layout = form.cleaned_data
        args = (form.cleaned_data, 'EG40RKV', 'Oro', self.issue, 'Daniel')
        self.assertEqual(set(dict(layers(*args, preview=True))), set(BLOCKS))
        output = dict(layers(*args, url='https://example.org'))
        self.assertEqual(list(output), ['recipient'])
        self.assertEqual(output['recipient'].size, (400,100))
        page = compose_page(self.category, self.issue, 'Daniel', 'https://example.org')
        left, top, _, _ = ImageChops.difference(page, background(None)).getbbox()
        self.assertGreaterEqual(left, 1700)
        self.assertGreaterEqual(top, 1385)
        self.assertTrue(render_pdf(self.category, self.issue, '', 'https://example.org').startswith(b'%PDF'))

    def test_bounds_and_square_qr(self):
        self.assertIn('station_x', Layout(dict(self.data, station_x=601)).errors)
        self.assertIn('qr_y', Layout(dict(self.data, qr_width=500)).errors)
        self.assertIn('date_height', Layout(dict(self.data, date_height=-1)).errors)
        qr = dict(layers(dict(self.data, qr_width=320), 'EG40RKV', 'Oro', self.issue, '', 'https://example.org'))['qr']
        self.assertEqual(qr.size, (320,320))
