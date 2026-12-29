"""Document decisions independent of HTTP, SQL and image encoding."""

from dataclasses import dataclass


@dataclass(frozen=True)
class CardFormat:
    faces: tuple[str, ...]
    content_type: str
    extension: str
    counter: str


FORMATS = {
    'PDF': CardFormat(('front', 'back'), 'application/pdf', 'pdf', 'pdf'),
    'FRONT': CardFormat(('front',), 'image/jpeg', 'front.jpg', 'front'),
    'JPEG': CardFormat(('back',), 'image/jpeg', 'back.jpg', 'back'),
}


def card_filename(call, design_id, number, fmt):
    suffix = f'-{design_id}' if design_id is not None else ''
    return f'QSL-{call.replace("/", "-")}{suffix}-{number}.{FORMATS[fmt].extension}'


def issue_diploma(award_id, category_id, call, *, reserve, render, record):
    """Commit the serial before rendering. A failed render must remain retryable."""
    category, issue = reserve(award_id, category_id, call)
    document = render(category, issue)
    record(issue.pk)
    return document, f'Diploma-{category.pk}-{issue.serial:05d}.pdf'
