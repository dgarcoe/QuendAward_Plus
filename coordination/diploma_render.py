"""Encode a diploma using the same layers as the design preview."""

from io import BytesIO
from PIL import ImageDraw

from .design_layers import overlay
from .diploma_layout import background, defaults, layers


def compose_page(category, issue, person, url):
    style = defaults(category)
    page = background(category.artwork, style)
    pen = ImageDraw.Draw(page, 'RGBA')
    if category.artwork and style['paper_bg_fit'] != 'solid' and style['panel']:
        pen.rounded_rectangle((230, 185, 1870, 1300), 30, fill=(9, 26, 44, 220))
    if style['divider']:
        pen.line((650, 710, 1450, 710), fill='#f6cc82', width=3)
    for key, layer in layers(style, category.award.name, category.name, issue, person, url):
        page.paste(layer, (style[key + '_x'], style[key + '_y']), layer)
    result = getattr(issue, 'result', {'minimum': 12, 'points': 85})
    overlay(
        page,
        style,
        'diploma',
        dict(
            call=issue.call,
            station=category.award.name,
            category=category.name,
            person=person,
            serial=f'{issue.serial:05d}',
            date=issue.issued_at.strftime('%Y-%m-%d'),
            total=result['minimum'],
            points=result['points'],
        ),
    )
    return page


def render_pdf(category, issue, person, url):
    page = compose_page(category, issue, person, url)
    buf = BytesIO()
    page.save(buf, 'PDF', resolution=180, quality=95)
    return buf.getvalue()
