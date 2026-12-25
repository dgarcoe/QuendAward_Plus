"""Bounded image validation shared by uploads and the legacy importer."""
from io import BytesIO
from urllib.parse import urlsplit
import warnings

from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _
from PIL import Image, UnidentifiedImageError

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 20_000_000
IMAGE_TYPES = {'JPEG': 'image/jpeg', 'PNG': 'image/png', 'GIF': 'image/gif'}


def validate_qrz_link(value):
    if not value:
        return
    try:
        url = urlsplit(value)
    except ValueError as exc:
        raise ValidationError('Introduce un enlace válido de qrz.com.') from exc
    if (url.scheme not in ('http', 'https') or url.hostname not in ('qrz.com', 'www.qrz.com')
            or url.username or url.password):
        raise ValidationError('Introduce un enlace HTTP o HTTPS de qrz.com.')


def validate_image(data, *, max_bytes=MAX_IMAGE_BYTES):
    if not data or len(data) > max_bytes:
        raise ValidationError(_('La imagen debe ocupar como máximo %(limit)d MB.'),
                              params={'limit': max_bytes // (1024 * 1024)})
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as image:
                image_type = IMAGE_TYPES.get(image.format)
                if image_type is None:
                    raise ValidationError('Usa una imagen JPG, PNG o GIF.')
                if image.width * image.height > MAX_IMAGE_PIXELS:
                    raise ValidationError('La imagen no puede superar los 20 megapíxeles.')
                image.verify()
            # Verify also that pixel data is decodable, including GIF frames.
            with Image.open(BytesIO(data)) as image:
                frame_pixels = 0
                for frame in range(getattr(image, 'n_frames', 1)):
                    image.seek(frame)
                    frame_pixels += image.width * image.height
                    if frame_pixels > 100_000_000:
                        raise ValidationError('La imagen animada tiene demasiados fotogramas o resolución.')
                    image.load()
    except (UnidentifiedImageError, OSError, ValueError, EOFError, Image.DecompressionBombError,
            Image.DecompressionBombWarning) as exc:
        raise ValidationError('El archivo no contiene una imagen válida o está dañado.') from exc
    return image_type
