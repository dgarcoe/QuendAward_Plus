"""Session-authenticated, single-contact entry from the operating panel."""

from uuid import NAMESPACE_URL, uuid5

from django import forms
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..adif import band_for_frequency
from ..award_access import require_access
from ..models import Award, Operator, QSO, QSOUploadBatch, Reservation


class Contact(forms.Form):
    call = forms.RegexField(
        r'^(?=.*[0-9])(?=.*[A-Za-z])[A-Za-z0-9]+(?:[/-][A-Za-z0-9]+)*$', max_length=20
    )
    rst_sent = forms.RegexField(r'^[+-]?[0-9A-Za-z]+$', max_length=10, required=False)
    rst_rcvd = forms.RegexField(r'^[+-]?[0-9A-Za-z]+$', max_length=10, required=False)
    frequency = forms.DecimalField(max_digits=13, decimal_places=6, required=False, min_value=0)
    comment = forms.CharField(max_length=255, required=False)

    def clean_call(self):
        return self.cleaned_data['call'].upper()


def reply(row):
    return JsonResponse(dict(call=row.call, utc=row.time_on.isoformat(), id=str(row.live_id)))


@login_required
@require_POST
@transaction.atomic
def submit(request, pk):
    # Same lock order as reservation changes. Never trust a client-supplied operator or slot.
    user = Operator.objects.select_for_update().get(pk=request.user.pk)
    award = get_object_or_404(Award.objects.select_for_update(), pk=pk)
    require_access(user, award)
    try:
        reservation = forms.IntegerField(min_value=1, max_value=2**63 - 1).clean(
            request.POST.get('reservation')
        )
        token = forms.UUIDField().clean(request.POST.get('token'))
    except forms.ValidationError:
        return JsonResponse({'error': 'stale'}, status=400)
    slot = Reservation.objects.filter(
        pk=reservation, award=award, operator=user, ended_at__isnull=True
    ).first()
    now = timezone.now()
    if not slot or not award.operating_at(now) or not award.allows(slot.band, slot.mode):
        return JsonResponse({'error': 'stale'}, status=409)
    batch_id = uuid5(
        NAMESPACE_URL,
        f'quendaward/live/{award.pk}/{user.pk}/{slot.pk}/{slot.started_at.isoformat()}',
    )
    rows = QSO.objects.filter(award=award, operator=user)
    if request.POST.get('action') == 'undo':
        last = rows.filter(batch_id=batch_id).order_by('-pk').first()
        if not last or last.live_id != token:
            return JsonResponse({'error': 'stale'}, status=409)
        last.delete()
        batch = QSOUploadBatch.objects.get(token=batch_id)
        if batch.inserted == 1:
            batch.delete()
        else:
            batch.inserted -= 1
            batch.parsed -= 1
            batch.save(update_fields=['inserted', 'parsed'])
        return JsonResponse({'removed': True})
    form = Contact(request.POST)
    if not form.is_valid():
        return JsonResponse({'error': 'invalid', 'field': next(iter(form.errors))}, status=400)
    data = form.cleaned_data
    freq = data['frequency']
    if freq is not None and (
        not freq or (slot.band != 'SAT' and band_for_frequency(freq) != slot.band)
    ):
        return JsonResponse({'error': 'frequency', 'field': 'frequency'}, status=400)
    live_id = uuid5(batch_id, str(token))
    prior = rows.filter(live_id=live_id).first()
    if prior:
        if all(getattr(prior, k) == v for k, v in data.items()):
            return reply(prior)
        return JsonResponse({'error': 'conflict'}, status=409)
    instant = now.time().replace(microsecond=0)
    same = rows.filter(call=data['call'], band=slot.band, mode=slot.mode, qso_date=now.date())
    if same.filter(time_on=instant).exists():
        return JsonResponse({'error': 'conflict'}, status=409)
    if not request.POST.get('repeat') == '1' and same.exists():
        return JsonResponse({'error': 'repeat'}, status=409)
    row = QSO.objects.create(
        **data,
        operator=user,
        award=award,
        band=slot.band,
        mode=slot.mode,
        qso_date=now.date(),
        time_on=instant,
        batch_id=batch_id,
        live_id=live_id,
        origin="Manual",
    )
    batch, _ = QSOUploadBatch.objects.get_or_create(
        token=batch_id,
        defaults=dict(
            operator=user,
            award=award,
            filename=f'LIVE · {slot.band} {slot.mode} · {slot.started_at:%Y-%m-%d %H:%M} UTC',
        ),
    )
    batch.parsed += 1
    batch.inserted += 1
    batch.save(update_fields=['parsed', 'inserted'])
    return reply(row)
