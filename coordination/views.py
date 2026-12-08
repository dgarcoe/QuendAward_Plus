from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from .forms import CallsignAuthenticationForm, ReservationForm, AwardForm
from .models import Award, Reservation, BANDS, MODES, BAND_MODES
from .services import can_manage, release, release_own, require_access, reserve

class OperatorLoginView(LoginView):
    template_name = "registration/login.html"
    authentication_form = CallsignAuthenticationForm
    redirect_authenticated_user = True

def visible_awards(user):
    awards = Award.objects.filter(is_active=True)
    if not (user.is_superuser or user.is_coordinator):
        awards = awards.filter(Q(is_restricted=False) | Q(members=user) | Q(managers=user)).distinct()
    return awards.order_by('name')


@login_required
@never_cache
def dashboard(request):
    awards = visible_awards(request.user)
    first_award = awards.first()
    if first_award:
        return award_detail(request, first_award.pk)
    return render(request, 'coordination/dashboard.html', {'awards': awards, 'tab': 'activity'})


@login_required
@never_cache
def award_detail(request, pk):
    award = get_object_or_404(Award, pk=pk)
    require_access(request.user, award)
    rows = list(Reservation.objects.filter(award=award, ended_at__isnull=True).select_related('operator'))
    slots = {(row.band, row.mode): row for row in rows}
    matrix = [{'band': band, 'cells': [{'band': band, 'mode': mode, 'enabled': mode in BAND_MODES[band],
                'reservation': slots.get((band, mode))} for mode in MODES]} for band in reversed(BANDS)]
    history = Reservation.objects.filter(award=award, ended_at__isnull=False).select_related('operator', 'released_by')[:20]
    return render(request, 'coordination/award.html', {'award': award, 'awards': visible_awards(request.user),
        'reservations': rows, 'matrix': matrix, 'modes': MODES, 'tab': 'activity',
        'operator_count': len({row.operator_id for row in rows}), 'band_count': len({row.band for row in rows}),
        'history': history, 'form': ReservationForm(), 'can_manage': can_manage(request.user, award)})


@login_required
@never_cache
def statistics(request, pk):
    from collections import defaultdict
    award = get_object_or_404(Award, pk=pk)
    require_access(request.user, award)
    rows = list(Reservation.objects.filter(award=award, ended_at__isnull=False).select_related('operator'))
    totals = defaultdict(float)
    for row in rows:
        totals[row.operator.username] += max(0, (row.ended_at - row.started_at).total_seconds()) / 60
    total = sum(totals.values())
    maximum = max(totals.values(), default=1) or 1
    operators = [{'name': name, 'minutes': round(minutes, 1), 'width': round(minutes / maximum * 100)}
                 for name, minutes in sorted(totals.items(), key=lambda item: -item[1])]
    return render(request, 'coordination/statistics.html', {'award': award, 'awards': visible_awards(request.user),
        'tab': 'stats', 'count': len(rows), 'total_minutes': round(total, 1),
        'average_minutes': round(total / len(rows), 1) if rows else 0,
        'operator_count': len(totals), 'operators': operators, 'history': rows[:20],
        'can_manage': can_manage(request.user, award)})


@login_required
@never_cache
def manage_awards(request, pk=None):
    global_admin = request.user.is_superuser or request.user.is_coordinator
    award = get_object_or_404(Award, pk=pk) if pk else None
    if not global_admin and (award is None or not can_manage(request.user, award)):
        raise PermissionDenied
    form = AwardForm(request.POST or None, instance=award)
    if not global_admin:
        # Only global coordinators can appoint managers, including themselves.
        form.fields.pop('managers')
    if request.method == 'POST' and form.is_valid():
        award = form.save()
        messages.success(request, 'Indicativo especial guardado.')
        return redirect('manage-award', pk=award.pk)
    awards = Award.objects.all() if global_admin else request.user.managed_awards.all()
    return render(request, 'coordination/manage.html', {'award': award, 'awards': awards.order_by('name'),
        'form': form, 'tab': 'manage', 'global_admin': global_admin, 'can_manage': bool(award)})


@login_required
@require_POST
def reserve_view(request, pk):
    award = get_object_or_404(Award, pk=pk)
    require_access(request.user, award)
    form = ReservationForm(request.POST)
    if form.is_valid():
        try:
            reserve(request.user, pk, **form.cleaned_data)
            messages.success(request, "Reserva confirmada.")
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
    else:
        messages.error(request, "Selecciona una banda y un modo válidos.")
    return redirect("award", pk=pk)

@login_required
@require_POST
def release_view(request, pk):
    row = get_object_or_404(Reservation, pk=pk)
    release(request.user, pk)
    messages.success(request, "Reserva liberada.")
    return redirect("award", pk=row.award_id)

@login_required
@require_POST
def logout_view(request):
    release_own(request.user)
    logout(request)
    return redirect("login")
