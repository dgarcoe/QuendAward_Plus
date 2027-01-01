"""Document decisions independent of HTTP, SQL and image encoding."""

from collections import Counter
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


def confirmed_count(groups):
    """Cumulative designs may share contacts with the general card."""
    if not groups:
        return 0
    if len(groups) == 1:
        return groups[0][1].paginator.count
    return len({row.pk for _, page in groups for row in page.paginator.object_list})


def card_groups(choices, design, page, *, downloading, paginate):
    """Page numbers are local to the selected design."""
    groups = []
    for item, rows in choices:
        if downloading and design and design != str(item.pk):
            continue
        selected = paginate(rows, page if design in (None, str(item.pk)) else 1)
        if selected is not None:
            groups.append((item, selected))
    return groups


@dataclass(frozen=True)
class CardOutput:
    data: bytes
    content_type: str
    filename: str | None


def render_card(item, call, page, number, pages, fmt, *, render):
    """Prepare a document. Proofs are always inline."""
    if fmt != 'PREVIEW' and fmt not in FORMATS:
        raise ValueError(fmt)
    data = render(item, call, page, number, pages, fmt)
    if fmt == 'PREVIEW':
        return CardOutput(data, 'image/jpeg', None)
    filename = card_filename(call, item.pk if item.starts else None, number, fmt)
    return CardOutput(data, FORMATS[fmt].content_type, filename)


def account_card(output, item, fmt, *, record):
    """Run after releasing the rendering slot, and only for downloadable files."""
    if output.filename:
        record(item, fmt)


def diploma_progress(categories, call, rows, rates, *, evaluate, matrix, counts, breakdown):
    """Compute each result once from a single duplicate-filtered contact snapshot."""
    rows = list(rows)
    modes, grid = matrix(rows)
    parts, points, grid = breakdown(rows, modes, grid, rates)
    results = [evaluate(category, call, rows) for category in categories]
    return results, {
        'earned_count': sum(bool(result['earned']) for result in results),
        'totals': counts(rows), 'modes': modes, 'grid': grid,
        'breakdown': parts, 'total_points': points,
    }


def participant_summary(categories, results, grid, modes, duplicates, plan, *, scored):
    """Expand the public matrix without adding discarded QSOs to eligible totals."""
    excluded = Counter(duplicates)
    valid = {(band, mode): cell if scored else (cell, None)
             for band, cells in grid for mode, cell in zip(modes, cells)}
    pairs = set(valid) | set(excluded)
    bands = list(dict.fromkeys([b for b, allowed in plan.items() if allowed]
                               + sorted({b for b, _ in pairs})))
    columns = list(dict.fromkeys([m for allowed in plan.values() for m in allowed]
                                 + list(modes) + sorted({m for _, m in pairs})))
    table = []
    for band in bands:
        cells = []
        for mode in columns:
            n, pts = valid.get((band, mode), (0, None))
            cells.append(dict(count=n, points=pts, duplicates=excluded[band, mode],
                              allowed=mode in plan.get(band, ())))
        table.append((band, cells))
    candidates = [(c, r) for c, r in zip(categories, results, strict=True)
                  if r['applicable'] and not r['earned']]
    closest = max(candidates, key=lambda pair: pair[1]['percent'], default=None)
    return dict(next_category=closest[0] if closest else None, duplicate_total=sum(excluded.values()),
                participant_grid=table, participant_modes=columns)
