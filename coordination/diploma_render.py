"""Encode a diploma using the same layers as the design preview."""

from io import BytesIO
from PIL import ImageDraw

from .diploma_layout import background, defaults, layers


def render_pdf(category, issue, person, url):
    page = background(category.artwork)
    style = defaults(category)
    pen = ImageDraw.Draw(page, 'RGBA')
    if category.artwork and style['panel']:
        pen.rounded_rectangle((230, 185, 1870, 1300), 30, fill=(9, 26, 44, 220))
    if style['divider']:
        pen.line((650, 710, 1450, 710), fill='#f6cc82', width=3)
    for key, layer in layers(style, category.award.name, category.name, issue, person, url):
        page.paste(layer, (style[key + '_x'], style[key + '_y']), layer)
    buf = BytesIO()
    page.save(buf, 'PDF', resolution=180, quality=95)
    return buf.getvalue()
