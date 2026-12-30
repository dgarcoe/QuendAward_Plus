"""One renderer for the draggable previews and the final PDF."""
from io import BytesIO

import qrcode
from django import forms
from django.utils.translation import gettext_lazy as _
from PIL import Image, ImageDraw, ImageFont, ImageOps

SIZE = (2100, 1485)
WHITE = '#f4f8ff'
GOLD = '#f6cc82'
FONTS = {'sans': 'DejaVuSans-Bold.ttf', 'serif': 'DejaVuSerif-Bold.ttf',
         'mono': 'DejaVuSansMono-Bold.ttf', 'regular': 'DejaVuSans.ttf'}
# Title, top-left corner, layer dimensions, default text size, colour
BLOCKS = {
    'heading': (_('Cabecera'), 300, 250, 1500, 90, 36, GOLD),
    'station': (_('Indicativo especial'), 300, 365, 1500, 190, 145, WHITE),
    'category': (_('Categoría'), 300, 555, 1500, 120, 78, GOLD),
    'recipient': (_('Indicativo del corresponsal'), 300, 755, 1500, 200, 148, WHITE),
    'person': (_('Nombre del corresponsal'), 400, 955, 940, 82, 50, WHITE),
    'serial': (_('Número'), 490, 1045, 800, 90, 56, GOLD),
    'date': (_('Fecha'), 490, 1145, 800, 80, 36, WHITE),
    'qr': ('QR', 1376, 986, 268, 268, 0, WHITE),
}


class Layout(forms.Form):
    heading_text = forms.CharField(label=_('Cabecera'), max_length=100, required=False,
                                   initial='A M A T E U R   R A D I O   ·   A W A R D')
    panel = forms.BooleanField(label=_('Panel oscuro sobre la imagen'), required=False, initial=True)
    divider = forms.BooleanField(label=_('Línea decorativa'), required=False, initial=True)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.groups = []
        for key, (title, x, y, w, h, size, colour) in BLOCKS.items():
            items = {
                'x': forms.IntegerField(label='X', min_value=0, max_value=SIZE[0]-1, initial=x),
                'y': forms.IntegerField(label='Y', min_value=0, max_value=SIZE[1]-1, initial=y),
            }
            self.fields[key+'_visible'] = forms.BooleanField(
                label=_('Mostrar'), initial=True, required=False)
            items['width'] = forms.IntegerField(
                label=_('Lado') if key == 'qr' else _('Ancho'), required=False,
                min_value=128 if key == 'qr' else 16,
                max_value=SIZE[1] if key == 'qr' else SIZE[0], initial=w)
            if key != 'qr':
                items['height'] = forms.IntegerField(
                    label=_('Alto'), min_value=16, max_value=SIZE[1], initial=h, required=False)
                items.update(
                    font=forms.ChoiceField(label=_('Tipografía'), initial='sans',
                                           choices=[(k, v[:-4]) for k, v in FONTS.items()]),
                    size=forms.IntegerField(label=_('Tamaño'), initial=size, min_value=12, max_value=SIZE[1]),
                    color=forms.RegexField(r'^#[a-fA-F0-9]{6}\Z', label=_('Texto'), initial=colour,
                                           widget=forms.TextInput(attrs={'type': 'color'})))
            for dimension in ('width', 'height'):
                if dimension in items:
                    items[dimension].widget.attrs['required'] = True
            self.fields.update({key+'_'+k: v for k, v in items.items()})
            self.groups.append((key, title, [self[key+'_visible'], *[self[key+'_'+k] for k in items]]))

    def clean(self):
        data = super().clean()
        for key, block in BLOCKS.items():
            prefix = key + '_'
            # Older clients omit both dimensions and visibility flags.
            if prefix+'width' not in self.data:
                data[prefix+'visible'] = self.initial.get(prefix+'visible', True)
            for i, dim in enumerate(('width', 'height')):
                name = prefix + dim
                if name in self.fields and data.get(name) is None:
                    data[name] = self.initial.get(name, block[3+i])
                extent = data[prefix+'width'] if key == 'qr' else data[name]
                pos = prefix + 'xy'[i]
                if pos in data and data[pos] + extent > SIZE[i]:
                    self.add_error(pos, _('El campo debe quedar dentro del diploma.'))
        return data


def defaults(category):
    return {k: v.initial for k, v in Layout().fields.items()} | category.layout


def background(artwork):
    page = Image.new('RGB', SIZE, '#102337')
    pen = ImageDraw.Draw(page, 'RGBA')
    if artwork:
        with Image.open(BytesIO(artwork)) as src:
            fitted = ImageOps.contain(src, SIZE)
            page.paste(fitted, ((SIZE[0]-fitted.width)//2, (SIZE[1]-fitted.height)//2))
    else:
        for x, y in ((-150, 1280), (2250, 205)):
            for r in range(200, 1900, 85):
                pen.ellipse((x-r, y-r, x+r, y+r), outline=(81, 170, 192, 34), width=3)
        for margin, width in ((50, 5), (68, 2)):
            pen.rectangle((margin, margin, 2100-margin, 1485-margin), outline='#dcbb7a', width=width)
    return page


def layers(style, station, category, issue, person, url=None, *, preview=False):
    labels = dict(heading=style['heading_text'], station=station, category=category,
                  recipient=issue.call, person=person, serial=f'Nº {issue.serial:05d}',
                  date=issue.issued_at.strftime('%Y-%m-%d UTC'), qr='QR')
    for key, value in labels.items():
        if not style.get(key+'_visible', True) and not preview:
            continue
        w = style.get(key+'_width', BLOCKS[key][3])
        h = w if key == 'qr' else style.get(key+'_height', BLOCKS[key][4])
        layer = Image.new('RGBA', (w, h))
        draw = ImageDraw.Draw(layer)
        if key == 'qr' and url:
            qr = qrcode.QRCode(box_size=1, border=4)
            qr.add_data(url)
            code = qr.make_image().convert('RGB')
            side = code.width * max(1, w // code.width)
            layer.paste(code.resize((side, side), Image.Resampling.NEAREST), ((w-side)//2, (h-side)//2))
        elif value:
            if key == 'qr':
                draw.rounded_rectangle((0, 0, w-1, h-1), radius=12, fill='white')
            font = ImageFont.truetype(FONTS[style.get(key+'_font', 'sans')], style.get(key+'_size', 60))
            left, top, right, bottom = draw.textbbox((0, 0), value, font=font)
            scale = min(1, (w-6)/max(1, right-left), (h-6)/max(1, bottom-top))
            if scale < 1:
                font = font.font_variant(size=max(1, int(font.size*scale)))
                left, top, right, bottom = draw.textbbox((0, 0), value, font=font)
            draw.text(((w-left-right)//2, (h-top-bottom)//2), value, font=font,
                      fill=style.get(key+'_color', '#102337'))
        yield key, layer
