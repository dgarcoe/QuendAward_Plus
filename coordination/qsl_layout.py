"""Layer geometry is expressed in pixels on a 1650 x 1050 canvas."""
import base64
from io import BytesIO

from .artwork_layout import add_background
from django import forms
from django.utils.translation import gettext_lazy as _
from PIL import Image, ImageColor, ImageDraw, ImageFont

FONTS = {'default': 'Pillow', 'sans': 'DejaVuSans-Bold', 'serif': 'DejaVuSerif',
         'mono': 'DejaVuSansMono'}
SIZES = {'recipient': (1100, 120), 'table': (1450, 340), 'note': (1200, 80)}


def defaults(card):
    x, y = 2 * card.horizontal, 6 * card.vertical
    return dict(recipient_x=x, recipient_y=y, table_x=x, table_y=y+120,
                note_x=225, note_y=15, note_text='',
                **{f'{key}_{prop}': value for key, size in zip(SIZES, (62, 35, 38))
                   for prop, value in dict(font='default', size=size, color='#ffffff',
                                           background='#05101f', opacity=92).items()},
                ) | card.layout


class Layout(forms.Form):
    note_text = forms.CharField(label=_('Agradecimiento'), max_length=90, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        add_background(self, 'front')
        add_background(self, 'back')
        for key, (width, height) in SIZES.items():
            fields = {
                'x': forms.IntegerField(label='X', min_value=0, max_value=1650-width),
                'y': forms.IntegerField(label='Y', min_value=0, max_value=1050-height),
                'font': forms.ChoiceField(label=_('Tipografía'), choices=list(FONTS.items())),
                'size': forms.IntegerField(label=_('Tamaño'), min_value=18,
                    max_value={'recipient': 82, 'table': 44, 'note': 54}[key]),
                'opacity': forms.IntegerField(label=_('Opacidad del fondo (%)'), min_value=0, max_value=100,
                    widget=forms.NumberInput(attrs={'type': 'range'})),
            }
            for field, title in [('color', _('Texto')), ('background', _('Fondo'))]:
                fields[field] = forms.RegexField(r'^#[a-fA-F0-9]{6}\Z', label=title,
                    widget=forms.TextInput(attrs={'type': 'color'}))
            self.fields.update({key+'_'+name: field for name, field in fields.items()})

    def groups(self):
        for key, title in zip(SIZES, (_('Corresponsal'), _('Tabla de contactos'), _('Agradecimiento'))):
            yield key, title, [self[name] for name in self.fields if name.startswith(key+'_')]


def paint(layout, key, call, rows, number, pages):
    def setting(field):
        return layout[key+'_'+field]

    layer = Image.new('RGBA', SIZES[key])
    draw = ImageDraw.Draw(layer)
    bg = ImageColor.getrgb(setting('background'))
    draw.rounded_rectangle((0, 0, layer.width-1, layer.height-1), radius=20,
                           fill=(*bg, round(setting('opacity')*2.55)))

    def text(x, y, value, width, size=None):
        size = size or setting('size')
        while True:
            font = (ImageFont.load_default(size=size) if setting('font') == 'default'
                    else ImageFont.truetype(FONTS[setting('font')]+'.ttf', size))
            if draw.textlength(value, font=font) <= width or size <= 10:
                break
            size -= 2
        draw.text((x, y), value, font=font, fill=setting('color'), anchor='lm')

    if key == 'recipient':
        text(36, 60, 'QSL TO', 160, 32)
        text(220, 60, call, 840)
    elif key == 'note':
        text(28, 40, layout['note_text'], 1144)
    else:
        columns = [36, 330, 570, 780, 1000, 1200, 1410]
        for x, title in zip(columns, ('DATE', 'UTC', 'BAND', 'MODE', 'RST TX', 'RST RX')):
            text(x, 35, title, 175, 24)
        if pages > 1:
            text(1320, 35, f'{number}/{pages}', 100, 19)
        for i, row in enumerate(rows):
            top = 70+i*65
            draw.line((35, top, 1415, top), fill=setting('color'), width=1)
            values = (row.qso_date.isoformat(), row.time_on.strftime('%H:%M:%S'),
                      row.band, row.mode, row.rst_sent or '-', row.rst_rcvd or '-')
            for x, end, value in zip(columns, columns[1:], values):
                text(x, top+32, value, end-x-15)
    return layer


def data_uri(image, fmt='PNG'):
    out = BytesIO()
    image.save(out, fmt, quality=94)
    return 'data:image/' + fmt.lower() + ';base64,' + base64.b64encode(out.getvalue()).decode()
