"""Atomic issue allocation and download accounting."""

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import F, Max
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.http import Http404

from ..diploma_rules import contacts, evaluate
from ..models import Award, Diploma, DiplomaIssue, QSLCard, QSLDownloadDay
from .application import FORMATS


@transaction.atomic
def reserve_issue(award_id, category_id, call):
    """Allocate one stable number per callsign, including retries after PDF failures."""
    award = Award.objects.select_for_update().get(pk=award_id)
    if award.scheduled:
        raise Http404
    # Serialize numbering per category and recheck the published rules on POST.
    category = get_object_or_404(
        Diploma.objects.select_for_update(), award=award, pk=category_id, enabled=True
    )
    category.award = award
    result = evaluate(category, call, contacts(award, call))
    if not result['earned']:
        raise PermissionDenied
    issue = category.issues.filter(call=call).first()
    if not issue:
        last = category.issues.aggregate(last=Max('serial'))['last'] or 0
        issue = category.issues.create(call=call, serial=last + 1)
    issue.result = result
    return category, issue


def record_diploma(issue_id):
    DiplomaIssue.objects.filter(pk=issue_id).update(downloads=F('downloads') + 1)


@transaction.atomic
def record_download(card, fmt):
    field = FORMATS[fmt].counter
    QSLCard.objects.filter(pk=card.pk).update(downloads=F('downloads') + 1)
    daily, _created = QSLDownloadDay.objects.get_or_create(card=card, day=timezone.now().date())
    QSLDownloadDay.objects.filter(pk=daily.pk).update(**{field: F(field) + 1})


def published_categories(award):
    return list(award.diplomas.filter(enabled=True).defer('artwork', 'layout'))


def public_card(award):
    card = award.qsl_cards.filter(enabled=True, starts=None).only(
        'award', 'token', 'public_title', 'public_logo', 'public_description'
    ).first()
    if card:
        card.award = award
    return card


def has_contact(award, call, day):
    return award.qsos.filter(call=call, qso_date=day).exists()


def discarded_pairs(award, call):
    if award.duplicate_rule == 'none':
        return ()
    from ..models import QSO
    return QSO.activity_duplicates(award).filter(call=call).values_list('band', 'mode')
