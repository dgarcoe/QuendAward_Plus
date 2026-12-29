"""Compose QSL faces and encode them without handling HTTP requests."""

from io import BytesIO
from PIL import Image, ImageDraw, ImageFont, ImageOps

from .documents.application import FORMATS
from .design_layers import overlay
from .qsl_layout import SIZES, defaults, paint

SIZE = (1650, 1050)


def label(draw, x, y, value, size, width, color='white'):
    font = ImageFont.load_default(size=size)
    while draw.textlength(value, font=font) > width and size > 12:
        size -= 2
        font = ImageFont.load_default(size=size)
    draw.text((x, y), value, font=font, fill=color, anchor='lm')


def background(award, artwork):
    canvas = Image.new('RGB', SIZE, '#0b2037')
    if artwork:
        with Image.open(BytesIO(artwork)) as src:
            fitted = ImageOps.contain(src, SIZE)
            canvas.paste(fitted, ((SIZE[0] - fitted.width) // 2, (SIZE[1] - fitted.height) // 2))
    draw = ImageDraw.Draw(canvas, 'RGBA')

    if not artwork:
        for radius in range(90, 1800, 75):
            draw.ellipse(
                (1370 - radius, 310 - radius, 1370 + radius, 310 + radius),
                outline=(75, 186, 233, 85),
                width=3,
            )
        draw.ellipse((1350, 290, 1390, 330), fill='#ffb350')
        label(draw, 95, 125, 'AMATEUR RADIO   /   QSL', 34, 960, '#6dd9ef')
        label(draw, 85, 305, award.name, 176, 1160)
        label(draw, 95, 470, 'SPECIAL EVENT STATION', 35, 980, '#ffb350')

    return canvas


def legacy_back(canvas, card, call, rows, number, pages):
    draw = ImageDraw.Draw(canvas, 'RGBA')
    # Keep published cards unchanged until the manager saves the new layout.
    x, y = round(200 * card.horizontal / 100), round(600 * card.vertical / 100)
    draw.rounded_rectangle((x, y, x + 1449, y + 449), radius=25, fill=(5, 16, 31, 235))
    draw.rounded_rectangle((x + 38, y + 31, x + 46, y + 101), radius=4, fill='#ffb350')
    label(draw, x + 70, y + 66, 'QSL TO', 32, 150, '#6dd9ef')
    label(draw, x + 245, y + 66, call, 62, 1000)
    if pages > 1:
        label(draw, x + 1280, y + 66, f'{number} / {pages}', 26, 140)
    columns = [55, 360, 610, 840, 1070, 1260]
    for offset, title in zip(columns, ('DATE', 'UTC', 'BAND', 'MODE', 'RST TX', 'RST RX')):
        label(draw, x + offset, y + 150, title, 26, 165, '#ffb350')
    for index, row in enumerate(rows):
        top = y + 180 + index * 63
        draw.line((x + 47, top, x + 1400, top), fill='#37506b', width=2)
        values = (
            row.qso_date.isoformat(),
            row.time_on.strftime('%H:%M:%S'),
            row.band,
            row.mode,
            row.rst_sent or '-',
            row.rst_rcvd or '-',
        )
        for offset, end, value in zip(columns, columns[1:] + [1420], values):
            label(draw, x + offset, top + 31, value, 35, end - offset - 12)


def back_face(card, call, rows, number, pages):
    canvas = background(card.award, card.artwork)
    if not card.layout:
        legacy_back(canvas, card, call, rows, number, pages)
        return canvas
    layout = defaults(card)
    for key in SIZES:
        if key == 'note' and not layout['note_text']:
            continue
        layer = paint(layout, key, call, rows, number, pages)
        canvas.paste(layer, (layout[key + '_x'], layout[key + '_y']), layer)
    return canvas


def draw_card(card, call, rows, number, pages, fmt='JPEG'):
    out = BytesIO()
    total = rows.paginator.count if hasattr(rows, 'paginator') else len(rows)
    values = dict(call=call, station=card.award.name, total=total)
    faces = []
    for side in FORMATS[fmt].faces:
        if side == 'front':
            canvas = background(card.award, card.front_artwork)
        else:
            canvas = back_face(card, call, rows, number, pages)
        faces.append(overlay(canvas, card.layout, side, values))
    if fmt == 'PDF':
        faces[0].save(out, 'PDF', save_all=True, append_images=faces[1:], quality=94, resolution=300)
    else:
        faces[0].save(out, 'JPEG', quality=94, dpi=(300, 300))
    return out.getvalue()
