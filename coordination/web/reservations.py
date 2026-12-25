from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as tr
from django.views.decorators.http import require_POST

from ..award_access import can_release, require_access
from ..forms import ReservationForm
from ..models import Award, Reservation
from ..services import release, reserve


@login_required
@require_POST
def reserve_view(request, pk):
    award = get_object_or_404(Award, pk=pk)
    require_access(request.user, award)
    form = ReservationForm(request.POST, award=award)
    if form.is_valid():
        if request.POST.get('confirmed') != '1':
            return render(
                request,
                'coordination/confirm.html',
                {
                    'award': award,
                    'tab': 'activity',
                    'title': tr('Confirmar reserva'),
                    'prompt': tr(
                        '¿Reservar %(band)s · %(mode)s en %(award)s? Si ya tienes una reserva en este indicativo, se liberará automáticamente.'
                    )
                    % {**form.cleaned_data, 'award': award.name},
                    'fields': form.cleaned_data,
                    'cancel_url': reverse('award', args=[pk]),
                },
            )
        try:
            reserve(request.user, pk, **form.cleaned_data)
            messages.success(request, tr('Reserva confirmada.'))
        except ValidationError as exc:
            messages.error(request, ' '.join(tr(message) for message in exc.messages))
    else:
        messages.error(request, tr('Selecciona una banda y un modo válidos.'))
    return redirect('award', pk=pk)


@login_required
@require_POST
def release_view(request, pk):
    row = get_object_or_404(Reservation, pk=pk)
    if not can_release(request.user, row):
        raise PermissionDenied
    if request.POST.get('confirmed') != '1':
        return render(
            request,
            'coordination/confirm.html',
            {
                'award': row.award,
                'tab': 'activity',
                'title': tr('Confirmar desbloqueo'),
                'prompt': tr('¿Liberar %(band)s · %(mode)s de %(operator)s en %(award)s?')
                % {
                    'band': row.band,
                    'mode': row.mode,
                    'operator': row.operator.username,
                    'award': row.award.name,
                },
                'cancel_url': reverse('award', args=[row.award_id]),
            },
        )
    release(request.user, pk)
    messages.success(request, tr('Reserva liberada.'))
    return redirect('award', pk=row.award_id)
