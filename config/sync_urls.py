"""OAuth endpoints for the desktop client. No client registration via web."""
from datetime import UTC, datetime
from uuid import NAMESPACE_URL, UUID, uuid5
from django.db import transaction
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST
from django.http import JsonResponse
from django.urls import path
from django.views.decorators.cache import never_cache
from oauth2_provider import views
from oauth2_provider.decorators import protected_resource

from coordination import sync_devices, sync_recovery

app_name = "oauth2_provider"


@never_cache
@require_GET
@protected_resource(scopes=["profile"])
def me(request):
    user = request.resource_owner
    if not user or not user.is_active:
        return JsonResponse({"error": "inactive"}, status=403)
    return JsonResponse({"username": user.get_username()})


@never_cache
@require_GET
@protected_resource(scopes=["profile", "reservations", "qso_write"])
def station(request):
    from coordination.award_access import can_access
    from coordination.models import Reservation

    user = request.resource_owner
    if not user or not user.is_active:
        return JsonResponse({"error": "inactive"}, status=403)
    now = timezone.now()
    rows = Reservation.objects.filter(
        operator=user, award__sync_disabled=False, ended_at__isnull=True, started_at__lte=now,
    ).select_related("award").order_by("award__name")
    active = [
        {"reservation": row.pk, "callsign": row.award.name, "band": row.band, "mode": row.mode}
        for row in rows
        if row.award.operating_at(now) and row.award.allows(row.band, row.mode)
        and can_access(user, row.award)
    ]
    return JsonResponse({"device": sync_devices.touch(request), "operator_id": user.pk, "username": user.get_username(), "reservations": active})


@csrf_exempt
@never_cache
@require_POST
@protected_resource(scopes=["qso_write"])
@transaction.atomic
def upload(request):
    from coordination.adif import band_for_frequency
    from coordination.award_access import can_access
    from coordination.models import Award, Operator, QSO, QSOUploadBatch, Reservation
    from coordination.web.live_qso import Contact

    if not request.resource_owner or not request.headers.get("Authorization", "").startswith("Bearer "):
        return JsonResponse({"error": "authorization"}, status=403)
    user = Operator.objects.select_for_update().filter(
        pk=request.resource_owner.pk, is_active=True
    ).first()
    if not user:
        return JsonResponse({"error": "inactive"}, status=403)
    data = request.POST
    form = Contact(data)
    try:
        reservation = int(data["reservation"])
        if not 0 < reservation < 2**63:
            raise ValueError
        instant = datetime.strptime(data["utc"], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=UTC)
        event_id = UUID(data["event_id"])
    except (ValueError, KeyError):
        return JsonResponse({"error": "invalid"}, status=400)
    if not form.is_valid():
        return JsonResponse({"error": "invalid"}, status=400)
    award_id = Reservation.objects.filter(pk=reservation, operator=user).values_list(
        "award_id", flat=True
    ).first()
    award = Award.objects.select_for_update().filter(pk=award_id).first()
    if not award or not can_access(user, award):
        return JsonResponse({"error": "reservation"}, status=409)
    if award.sync_disabled:
        return JsonResponse({"error": "disabled"}, status=409)
    slot = Reservation.objects.select_for_update().filter(
        pk=reservation, operator=user, award=award
    ).first()
    if (not slot or award.name.upper() != data.get("station") or
            slot.band != data.get("band") or slot.mode != data.get("mode")):
        return JsonResponse({"error": "reservation"}, status=409)
    values = form.cleaned_data
    freq = values["frequency"]
    if freq is not None and (not freq or band_for_frequency(freq) != slot.band):
        return JsonResponse({"error": "frequency"}, status=400)
    batch_id = uuid5(NAMESPACE_URL, f"quendasync/{user.pk}/{award.pk}/{slot.pk}")
    key = uuid5(batch_id, str(event_id))
    values.update(qso_date=instant.date(), time_on=instant.time(), band=slot.band, mode=slot.mode)
    rows = QSO.objects.filter(operator=user, award=award)
    previous = rows.filter(live_id=key).first()
    if previous:
        if all(getattr(previous, k) == v for k, v in values.items()):
            return JsonResponse({"event_id": str(event_id), "saved": True})
        return JsonResponse({"error": "conflict"}, status=409)
    if sync_recovery.SyncDeletion.objects.filter(live_id=key).exists():
        return JsonResponse({"error": "deleted"}, status=409)
    slot.award = award
    if not sync_recovery.allowed_time(slot, instant):
        return JsonResponse({"error": "stale"}, status=409)
    if rows.filter(call=values["call"], band=slot.band, mode=slot.mode,
                   qso_date=instant.date(), time_on=instant.time()).exists():
        return JsonResponse({"error": "duplicate"}, status=409)
    origin = data.get("origin", "QuendaSync")
    if origin not in ("N1MM+", "WSJT-X", "JTDX", "QuendaSync", "ADIF"):
        return JsonResponse({"error": "invalid"}, status=400)
    row = QSO.objects.create(origin=origin, operator=user, award=award, batch_id=batch_id, live_id=key, **values)
    batch, _ = QSOUploadBatch.objects.get_or_create(
        token=batch_id, defaults=dict(operator=user, award=award,
                                    filename=f"QuendaSync · {slot.band} {slot.mode} · {slot.pk}"),
    )
    sync_devices.touch(request, row)
    batch.parsed += 1
    batch.inserted += 1
    batch.save(update_fields=["parsed", "inserted"])
    return JsonResponse({"event_id": str(event_id), "saved": True}, status=201)


@csrf_exempt
@never_cache
@require_POST
@protected_resource(scopes=["reservations", "qso_write"])
def presence(request):
    from decimal import Decimal
    from coordination.adif import band_for_frequency
    from coordination.award_access import can_access
    from coordination.models import Reservation

    user = request.resource_owner
    if not user or not user.is_active or not request.headers.get("Authorization", "").startswith("Bearer "):
        return JsonResponse({"error": "authorization"}, status=403)
    try:
        pk = int(request.POST["reservation"])
        hz = int(request.POST.get("hz", "0"))
        if not 0 < pk < 2**63 or not 0 <= hz <= 10**12:
            raise ValueError
    except (ValueError, KeyError):
        return JsonResponse({"error": "invalid"}, status=400)
    now = timezone.now()
    rows = Reservation.objects.filter(
        pk=pk, operator=user, award__sync_disabled=False, ended_at__isnull=True, started_at__lte=now,
    )
    slot = rows.select_related("award").first()
    if (not slot or not can_access(user, slot.award) or not slot.award.operating_at(now)
            or not slot.award.allows(slot.band, slot.mode)):
        return JsonResponse({"error": "stale"}, status=409)
    if hz and (request.POST.get("mode") != slot.mode or
               band_for_frequency(Decimal(hz) / 1000000) != slot.band):
        return JsonResponse({"error": "radio"}, status=400)
    updated = rows.filter(band=slot.band, mode=slot.mode).update(
        sync_seen_at=now, sync_hz=hz or None,
    )
    if not updated:
        return JsonResponse({"error": "stale"}, status=409)
    return JsonResponse({"reservation": slot.pk})


urlpatterns = [
    path("ledger/", sync_recovery.ledger, name="ledger"),
    path("correct/", sync_recovery.correct, name="correct"),
    path("devices/", sync_devices.devices, name="devices"),
    path("download/", sync_devices.download, name="download"),
    path("presence/", presence, name="presence"),
    path("contacts/", upload, name="upload"),
    path("station/", station, name="station"),
    path("authorize/", views.AuthorizationView.as_view(), name="authorize"),
    path("token/", views.TokenView.as_view(), name="token"),
    path("revoke/", views.RevokeTokenView.as_view(), name="revoke-token"),
    path("me/", me, name="me"),
    path("sessions/", views.AuthorizedTokensListView.as_view(), name="authorized-token-list"),
    path("sessions/<slug:pk>/delete/", views.AuthorizedTokenDeleteView.as_view(),
         name="authorized-token-delete"),
]
