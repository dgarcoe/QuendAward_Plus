"""Background controls shared by diploma and QSL editors and file renderers."""
from io import BytesIO

from django import forms
from django.utils.translation import gettext_lazy as _
from PIL import Image

COLORS = {'paper': '#102337', 'front': '#0b2037', 'back': '#0b2037'}


def add_background(form, face):
    prefix = face + '_bg_'
    fields = {
        'fit': forms.ChoiceField(label=_('Ajuste'), initial='contain', choices=[
            ('contain', _('Ajustar')), ('cover', _('Rellenar')),
            ('stretch', _('Estirar')), ('solid', _('Solo color'))]),
        'color': forms.RegexField(r'^#[a-fA-F0-9]{6}\Z', label=_('Color de fondo'),
                                  initial=COLORS[face], widget=forms.TextInput(attrs={'type': 'color'})),
        'zoom': forms.IntegerField(label=_('Zoom (%)'), min_value=10, max_value=500, initial=100),
        'x': forms.IntegerField(label='X (%)', min_value=-100, max_value=100, initial=0),
        'y': forms.IntegerField(label='Y (%)', min_value=-100, max_value=100, initial=0),
    }
    # Accept legacy submissions without the new controls.
    if form.is_bound and prefix+'fit' not in form.data:
        form.data = form.data.copy()
        for key, field in fields.items():
            name = prefix + key
            form.data[name] = form.initial.get(name, field.initial)
    form.fields.update({prefix+k: v for k, v in fields.items()})
    setattr(form, face+'_controls', [form[prefix+k] for k in fields])


def compose_background(size, raw, layout, face, plain):
    prefix = face + '_bg_'
    style = layout or {}
    fit = style.get(prefix+'fit', 'contain')
    canvas = Image.new('RGB', size, style.get(prefix+'color', COLORS[face]))
    if fit == 'solid':
        return canvas
    zoom = style.get(prefix+'zoom', 100) / 100
    width, height = size
    with Image.open(BytesIO(raw)) if raw else plain() as source:
        if fit == 'stretch':
            w, h = width * zoom, height * zoom
        else:
            scale = (max if fit == 'cover' else min)(width/source.width, height/source.height)
            w, h = source.width * scale * zoom, source.height * scale * zoom
        w, h = max(1, round(w)), max(1, round(h))
        x = (width-w)//2 + round(width*style.get(prefix+'x', 0)/100)
        y = (height-h)//2 + round(height*style.get(prefix+'y', 0)/100)
        # Resize only the visible source rectangle, even for panoramic artwork.
        l, t, r, b = max(0, x), max(0, y), min(width, x+w), min(height, y+h)
        if r > l and b > t:
            box = ((l-x)*source.width/w, (t-y)*source.height/h,
                   (r-x)*source.width/w, (b-y)*source.height/h)
            canvas.paste(source.resize((r-l, b-t), Image.Resampling.BICUBIC, box), (l, t))
    return canvas


def draft_artwork(raw):
    """Keep the original aspect ratio on a bound preview or validation error."""
    with Image.open(BytesIO(raw)) as image:
        return image.convert('RGB')
