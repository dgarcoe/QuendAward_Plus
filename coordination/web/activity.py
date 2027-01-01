from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404, render
from django.template.loader import render_to_string
from django.views.decorators.cache import never_cache

from ..award_access import can_manage, require_access, visible_awards
from ..dx_cluster import panel_context
from ..models import Award, Reservation
from ..services import close_expired
from ..statistics import summarize
from .panel import operator_metrics, activity_context, activity_snapshot, matrix_context


@login_required
@never_cache
def dashboard(request):
    awards = visible_awards(request.user)
    first_award = (
        awards.filter(pk=request.session.get('current_award_id')).first() or awards.first()
    )
    if not first_award:
        first_award = (
            visible_awards(request.user, include_closed=True).order_by('-end_date').first()
        )
    if first_award:
        return award_detail(request, first_award.pk)
    return render(request, 'coordination/dashboard.html', {'awards': awards, 'tab': 'activity'})


@login_required
@never_cache
def award_detail(request, pk):
    award = get_object_or_404(Award, pk=pk)
    require_access(request.user, award)
    request.session['current_award_id'] = award.pk
    context = activity_context(request, award)
    context.update(panel_context(request.user, award))
    return render(request, 'coordination/award.html', context)


@login_required
@never_cache
def activity_state(request, pk):
    award = get_object_or_404(Award, pk=pk)
    require_access(request.user, award)
    rows, revision = activity_snapshot(request, award)
    if request.GET.get('revision') == revision:
        result = {'revision': revision}
        if request.GET.get('metrics') == '1':
            slot = next((r for r in rows if r.operator_id == request.user.pk), None)
            result['metrics'] = render_to_string('coordination/operator_metrics.html', {
                'own_slot': slot, 'metrics': operator_metrics(award, slot),
            })
        return JsonResponse(result)
    # A fragment needs the user and CSRF token but not the navigation context processors.
    context = matrix_context(request, award, rows)
    context.update(user=request.user, csrf_token=get_token(request))
    return JsonResponse(
        {
            'revision': revision,
            'html': render_to_string('coordination/live_matrix.html', context),
        }
    )


@login_required
@never_cache
def statistics(request, pk):
    award = get_object_or_404(Award, pk=pk)
    require_access(request.user, award)
    close_expired(award)
    rows = list(
        Reservation.objects.filter(award=award, ended_at__isnull=False).select_related('operator')
    )
    section = request.GET.get('section', 'timeline')
    if section not in ('timeline', 'operators', 'bands', 'hours', 'recent'):
        section = 'timeline'
    request.session['current_award_id'] = award.pk
    manager = can_manage(request.user, award)
    context = summarize(rows)
    context.update(
        {
            'award': award,
            'awards': visible_awards(request.user, include_closed=True),
            'tab': 'stats',
            'reports': request.GET.get('reports') == '1',
            'in_management': request.GET.get('from') == 'manage' and manager,
            'section': section,
            'history': rows[:20],
            'can_manage': manager,
        }
    )
    return render(request, 'coordination/statistics.html', context)
