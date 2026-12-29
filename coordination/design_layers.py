"""Portable, bounded overlays. Only our schema is accepted, never Fabric objects or URLs."""

import base64
import json
import re
from io import BytesIO

from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.utils.translation import gettext as _
from PIL import Image, ImageDraw, ImageFont

from .diploma_layout import FONTS
from .qsl_layout import data_uri

SAMPLE = dict(
    call='EA1TEST',
    station='EG40RKV',
    total=12,
    person='María López',
    category='Oro',
    serial='00001',
    date='2026-06-23',
    points=85,
)
PNG = 'data:image/png;base64,'


def image_data(value):
    if not isinstance(value, str) or not value.startswith(PNG):
        raise ValueError
    with Image.open(
        BytesIO(base64.b64decode(value[len(PNG) :], validate=True)), formats=['PNG']
    ) as src:
        if max(src.size) > 1600:
            raise ValueError
        return src.convert('RGBA')


def validate_layers(raw, diploma):
    if len(raw.encode()) > 1800000:
        raise ValueError
    items = json.loads(raw)
    if type(items) is not list or len(items) > 32:
        raise ValueError
    width, height = (2100, 1485) if diploma else (1650, 1050)
    result = []
    pixels = 0
    for item in items:
        if type(item) is not dict:
            raise ValueError
        layer = {key: item[key] for key in ('face', 'kind', 'x', 'y', 'w', 'h', 'angle', 'opacity')}
        if layer['face'] not in (('diploma',) if diploma else ('front', 'back')):
            raise ValueError
        for key, lo, hi in [
            ('x', 0, width),
            ('y', 0, height),
            ('w', 1, width),
            ('h', 1, height),
            ('angle', -360, 360),
            ('opacity', 0, 100),
        ]:
            if type(layer[key]) is not int or not lo <= layer[key] <= hi:
                raise ValueError
        pixels += layer['w'] * layer['h']
        if pixels > 18000000:
            raise ValueError
        layer['locked'] = item.get('locked') is True
        if layer['kind'] == 'image':
            layer['src'] = data_uri(image_data(item['src']))
        else:
            if layer['kind'] not in ('rect', 'ellipse', 'line', 'text') or not re.fullmatch(
                '#[0-9a-fA-F]{6}', item['color']
            ):
                raise ValueError
            layer['color'] = item['color']
            if layer['kind'] == 'text':
                text = item['text']
                if (
                    not isinstance(text, str)
                    or len(text) > 350
                    or text.count('\n') > 10
                    or item['font'] not in FONTS
                ):
                    raise ValueError
                if type(item['size']) is not int or not 8 <= item['size'] <= 240:
                    raise ValueError
                layer.update(text=text, font=item['font'], size=item['size'])
        result.append(layer)
    if len(json.dumps(result, ensure_ascii=False).encode()) > 1800000:
        raise ValueError
    return result


def read_layers(request, layout, diploma=False):
    if 'overlays' not in request.POST:
        return layout.get('overlays', [])
    try:
        return validate_layers(request.POST['overlays'], diploma)
    except (
        ValueError,
        TypeError,
        KeyError,
        OSError,
        Image.DecompressionBombError,
        RecursionError,
        OverflowError,
        SyntaxError,
    ):
        raise ValidationError(
            _('Revisa las capas. Máximo 32 elementos y 1,8 MB en conjunto.')
        ) from None


def layer_bitmap(layer, values):
    size = layer['w'], layer['h']
    if layer['kind'] == 'image':
        return image_data(layer['src']).resize(size, Image.Resampling.LANCZOS)
    img = Image.new('RGBA', size)
    draw = ImageDraw.Draw(img)
    box = (0, 0, size[0] - 1, size[1] - 1)
    if layer['kind'] == 'text':
        value = re.sub(r'\{([a-z]+)\}', lambda m: str(values.get(m[1], m[0])), layer['text'])
        if not value.strip():
            return img
        font = ImageFont.truetype(FONTS[layer['font']], layer['size'])
        while True:
            l, t, r, b = draw.multiline_textbbox((0, 0), value, font=font, align='center')
            ratio = min(size[0] / max(1, r - l), size[1] / max(1, b - t))
            if ratio >= 1 or font.size <= 1:
                break
            font = font.font_variant(size=max(1, int(font.size * ratio)))
        draw.multiline_text(
            ((size[0] - l - r) // 2, (size[1] - t - b) // 2),
            value,
            font=font,
            align='center',
            fill=layer['color'],
        )
    elif layer['kind'] == 'ellipse':
        draw.ellipse(box, fill=layer['color'])
    else:
        draw.rectangle(box, fill=layer['color'])
    return img


def overlay_preview(request, award, diploma=False):
    try:
        items = read_layers(request, {}, diploma)
        if len(items) != 1 or items[0]['kind'] != 'text':
            raise ValueError
        values = dict(
            SAMPLE, station=award.name, category=request.POST.get('name', '')[:60] or _('Categoría')
        )
        return JsonResponse({'src': data_uri(layer_bitmap(items[0], values))})
    except (ValidationError, ValueError):
        return JsonResponse({}, status=400)


def overlay(canvas, layout, face, values):
    for layer in layout.get('overlays', []):
        if layer['face'] != face:
            continue
        img = layer_bitmap(layer, values)
        if layer['angle']:
            img = img.rotate(-layer['angle'], resample=Image.Resampling.BICUBIC, expand=True)
        mask = img.getchannel('A').point(lambda a: a * layer['opacity'] / 100)
        canvas.paste(img, (layer['x'] - img.width // 2, layer['y'] - img.height // 2), mask)
    return canvas
