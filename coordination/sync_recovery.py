"""Owner-scoped reconciliation and explicit optimistic updates for QuendaSync."""
from datetime import datetime, UTC
from hashlib import sha256
import json
from uuid import UUID, NAMESPACE_URL, uuid5

from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST
from oauth2_provider.decorators import protected_resource

from .adif import band_for_frequency
from .award_access import can_access
from .models import Award, Operator, QSO, QSOUploadBatch, Reservation, SyncDeletion
from .web.live_qso import Contact


def allowed_time(slot, instant):
    return (slot.started_at.replace(microsecond=0) <= instant <= timezone.now()
            and (not slot.ended_at or instant < slot.ended_at)
            and slot.award.operating_at(instant) and not slot.award.log_locked
            and slot.award.allows(slot.band, slot.mode))


def describe(row):
    fields = dict(call=row.call, band=row.band, mode=row.mode,
                  utc=datetime.combine(row.qso_date, row.time_on).isoformat(),
                  frequency=str(row.frequency) if row.frequency else "",
                  rst_sent=row.rst_sent, rst_rcvd=row.rst_rcvd, origin=row.origin,
                  live=str(row.live_id or ""))
    version = [row.pk, fields, row.comment, row.name, row.qth, row.gridsquare, str(row.batch_id)]
    fields["version"] = sha256(json.dumps(version, sort_keys=True).encode()).hexdigest()
    return fields


def denied(reason, status=409):
    return JsonResponse({"error": reason}, status=status)


@never_cache
@require_GET
@protected_resource(scopes=["reservations", "qso_manage"])
def ledger(request):
    user = request.resource_owner
    if not user or not user.is_active or not request.headers.get("Authorization", "").startswith("Bearer "):
        return denied("authorization", 403)
    name = request.GET.get("station", "").strip()
    if not name or len(name) > 120:
        return denied("invalid", 400)
    award = Award.objects.filter(name__iexact=name).first()
    if not award or not can_access(user, award) or award.sync_disabled:
        return denied("reservation")
    slots = Reservation.objects.filter(operator=user, award=award).values(
        "pk", "band", "mode", "started_at", "ended_at")
    rows = QSO.objects.filter(operator=user, award=award).order_by("pk")
    return JsonResponse(dict(
        owner=user.pk, station=award.name.upper(), award=award.pk,
        locked=award.log_locked or not award.is_active,
        reservations=[dict(id=s["pk"], band=s["band"], mode=s["mode"],
                           start=s["started_at"].astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S"),
                           end=s["ended_at"].astimezone(UTC).replace(tzinfo=None).isoformat()
                           if s["ended_at"] else "") for s in slots],
        rows=[describe(row) for row in rows.iterator()],
        removed=list(SyncDeletion.objects.filter(operator=user, award=award)
                     .values_list("live_id", flat=True))))


@csrf_exempt
@never_cache
@require_POST
@protected_resource(scopes=["reservations", "qso_manage", "qso_write"])
@transaction.atomic
def correct(request):
    data = request.POST
    if not request.resource_owner or not request.headers.get("Authorization", "").startswith("Bearer "):
        return denied("authorization", 403)
    user = Operator.objects.select_for_update().filter(pk=request.resource_owner.pk, is_active=True).first()
    if not user:
        return denied("authorization", 403)
    try:
        pk = int(data["reservation"])
        event = UUID(data["event_id"])
        if not 0 < pk < 2**63 or data["action"] not in ("replace", "delete"):
            raise ValueError
    except (ValueError, KeyError):
        return denied("invalid", 400)
    slots = Reservation.objects.filter(pk=pk, operator=user)
    award = Award.objects.select_for_update().filter(
        pk=slots.values_list("award_id", flat=True).first()).first()
    if not award or not can_access(user, award) or award.name.upper() != data.get("station"):
        return denied("reservation")
    if award.sync_disabled or award.log_locked or not award.is_active:
        return denied("locked")
    slot = slots.select_for_update().filter(award=award).first()
    if not slot:
        return denied("reservation")
    batch_id = uuid5(NAMESPACE_URL, f"quendasync/{user.pk}/{award.pk}/{slot.pk}")
    key = uuid5(batch_id, str(event))
    rows = QSO.objects.filter(operator=user, award=award)
    row = rows.select_for_update().filter(batch_id=batch_id, live_id=key).first()
    if not row or describe(row)["version"] != data.get("version"):
        return denied("conflict")
    if data["action"] == "delete":
        if data.get("confirm") != "delete":
            return denied("confirmation", 400)
        SyncDeletion.objects.create(live_id=key, operator=user, award=award)
        row.delete()
        batch = QSOUploadBatch.objects.select_for_update().filter(
            token=batch_id, operator=user, award=award).first()
        if batch:
            if batch.inserted <= 1:
                batch.delete()
            else:
                batch.inserted -= 1
                batch.parsed = max(0, batch.parsed - 1)
                batch.save(update_fields=["inserted", "parsed"])
    else:
        form = Contact(data)
        try:
            instant = datetime.strptime(data["utc"], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=UTC)
        except (ValueError, KeyError):
            return denied("invalid", 400)
        if not form.is_valid():
            return denied("invalid", 400)
        if (slot.band != data.get("band") or slot.mode != data.get("mode")
                or not allowed_time(slot, instant)):
            return denied("stale")
        values = form.cleaned_data
        frequency = values["frequency"]
        if frequency is not None and band_for_frequency(frequency) != slot.band:
            return denied("frequency", 400)
        if rows.exclude(pk=row.pk).filter(call=values["call"], band=slot.band, mode=slot.mode,
                                          qso_date=instant.date(), time_on=instant.time()).exists():
            return denied("duplicate")
        for field in ("call", "rst_sent", "rst_rcvd", "frequency"):
            setattr(row, field, values[field])
        row.qso_date, row.time_on = instant.date(), instant.time()
        row.save(update_fields=["call", "rst_sent", "rst_rcvd", "frequency", "qso_date", "time_on"])
    return JsonResponse({"event_id": str(event), "action": data["action"]})
