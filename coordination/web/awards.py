from datetime import timedelta

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from ..award_access import can_manage, is_admin, require_access
from ..forms import AwardForm
from ..public_lookup import diploma_path, public_path
from ..models import BAND_MODES, BANDS, MODES, Award, AwardImage, Operator


@login_required
@never_cache
@transaction.atomic
def manage_awards(request, pk=None):
    if request.method == 'POST':
        request.user = Operator.objects.select_for_update().get(pk=request.user.pk)
    global_admin = is_admin(request.user)
    awards = Award.objects.all() if global_admin else request.user.managed_awards.all()
    if pk is None and request.method == 'GET' and request.GET.get('new') != '1':
        if not global_admin and not awards.exists():
            raise PermissionDenied
        groups = {'current': [], 'previous': []}
        query = request.GET.get('q', '').strip()
        if query:
            awards = awards.filter(name__icontains=query)
        awards = awards.annotate(
            contacts_total=Count('qsos'), logged_operators=Count('qsos__operator', distinct=True)
        )
        for item in awards.order_by('-end_date', 'name'):
            key = 'current' if item.is_active and not item.finished else 'previous'
            groups[key].append(item)
        selected_pk = request.session.get('current_award_id')
        previous = request.GET.get('show') == 'previous' or (
            'show' not in request.GET and (
                (not groups['current'] and bool(groups['previous']))
                or any(item.pk == selected_pk for item in groups['previous'])
            )
        )
        return render(request, 'coordination/award_directory.html', {
            'show_previous': previous, 'query': query,
            'items': groups['previous' if previous else 'current'],
            'tab': 'directory', 'global_admin': global_admin, **groups,
        })
    awards_query = (
        Award.objects.select_for_update() if request.method == 'POST' else Award.objects.all()
    )
    if pk:
        award = get_object_or_404(awards_query, pk=pk)
    else:
        selected = (
            None if request.GET.get('new') == '1' else request.session.get('current_award_id')
        )
        award = get_object_or_404(awards_query, pk=selected) if selected else None
    if not global_admin and (pk is None or award is None or not can_manage(request.user, award)):
        raise PermissionDenied
    if award and request.session.get('current_award_id') != award.pk:
        request.session['current_award_id'] = award.pk
    if award and request.method == 'GET' and request.GET.get('summary') == '1':
        card = award.qsl_cards.filter(starts=None, enabled=True).only('token', 'award').first()
        published = award.diplomas.filter(enabled=True).count()
        return render(request, 'coordination/award_summary.html', {
            'award': award, 'tab': 'manage', 'can_manage': True, 'summary_view': True,
            'totals': award.qsos.aggregate(contacts=Count('pk'), stations=Count('call', distinct=True),
                                           operators=Count('operator', distinct=True)),
            'members': award.members.filter(is_active=True).count(),
            'qsl_url': public_path(card) if card else '',
            'diploma_url': diploma_path(award) if published else '',
            'published': published, 'categories': award.diplomas.count(),
        })
    if award and award.frozen and request.method == 'POST':
        raise PermissionDenied
    form = AwardForm(
        request.POST if request.method == 'POST' else None, request.FILES or None, instance=award
    )
    if award and award.finished:
        for key in ('name', 'start_date', 'end_date', 'time_zone'):
            form.fields[key].disabled = True
    if not global_admin:
        # Only global coordinators can appoint managers, including themselves.
        form.fields.pop('managers')
    for name in ('members', 'managers'):
        if name in form.fields:
            field = form.fields[name]
            field.widget = forms.CheckboxSelectMultiple(attrs={'class': 'operator-choices'})
            field.queryset = field.queryset.order_by('username')
    if request.method == 'POST' and form.is_valid():
        award = form.save()
        messages.success(request, 'Indicativo especial guardado.')
        return redirect('manage-award', pk=award.pk)
    slot_selection = (
        form.data.getlist('allowed_slots')
        if form.is_bound
        else ([f'{b}|{m}' for b, m in award.allowed_slots] if award and award.allowed_slots else [])
    )
    permission_rows = [
        {
            'band': band,
            'cells': [
                {'mode': mode, 'compatible': mode in BAND_MODES[band], 'value': f'{band}|{mode}'}
                for mode in MODES
            ],
        }
        for band in BANDS
    ]
    return render(
        request,
        'coordination/manage.html',
        {
            'award': award,
            'awards': awards.order_by('name'),
            'form': form,
            'tab': 'manage',
            'creating': award is None,
            'global_admin': global_admin,
            'can_manage': bool(award),
            'has_image': form.has_image,
            'bands': BANDS,
            'modes': MODES,
            'permission_rows': permission_rows,
            'slot_selection': slot_selection,
        },
    )


@login_required
@never_cache
def award_image(request, pk):
    award = get_object_or_404(Award, pk=pk)
    require_access(request.user, award)
    picture = get_object_or_404(AwardImage, award=award)
    response = HttpResponse(bytes(picture.data), content_type=picture.content_type)
    response['X-Content-Type-Options'] = 'nosniff'
    return response


@login_required
@require_POST
@transaction.atomic
def award_review(request, pk):
    award = get_object_or_404(Award.objects.select_for_update(), pk=pk)
    action = request.POST.get('review')
    if not is_admin(request.user) or not award.finished or action not in ('open', 'close'):
        raise PermissionDenied
    award.review_until = timezone.now() + timedelta(hours=24) if action == 'open' else None
    award.save(update_fields=['review_until'])
    return redirect('manage-award', pk=pk)
