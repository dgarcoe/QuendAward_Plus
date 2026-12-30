"""One device per OAuth authorization, stable across refresh token rotation."""
from hashlib import sha256
from pathlib import Path

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods
from oauth2_provider.models import RefreshToken

from .models import SyncDevice


def grants(user):
    return RefreshToken.objects.filter(
        user=user, application__client_id="quendasync", revoked__isnull=True,
        token_family__isnull=False,
    )


def touch(request, qso=None):
    raw = request.headers.get("Authorization", "").partition(" ")[2]
    family = grants(request.resource_owner).filter(
        access_token__token_checksum=sha256(raw.encode()).hexdigest()
    ).values_list("token_family", flat=True).first()
    if not family:
        return None
    values = {"seen": timezone.now()}
    if qso:
        values["last_qso"] = qso
    device, _ = SyncDevice.objects.update_or_create(
        family=family, operator=request.resource_owner, defaults=values,
    )
    return device.pk


def package():
    folder = Path(settings.BASE_DIR)
    new = folder / "QuendaSync-Windows-x64-Recovery.zip"
    old = folder / "QuendaSync-Windows-x64-Integration.zip"
    return old if not new.is_file() and old.is_file() else new


@login_required
@never_cache
@require_GET
def download(request):
    try:
        return FileResponse(package().open("rb"), as_attachment=True, filename=package().name)
    except FileNotFoundError:
        raise Http404


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def devices(request):
    active = SyncDevice.objects.filter(
        operator=request.user, family__in=grants(request.user).values("token_family")
    )
    if request.method == "POST":
        key = request.POST.get("device", "")
        if not (key.isascii() and key.isdigit() and len(key) <= 18):
            return HttpResponseBadRequest()
        device = get_object_or_404(active, pk=key)
        if request.POST.get("action") == "revoke":
            RefreshToken.revoke_family(device.family)
        elif request.POST.get("action") == "rename":
            device.label = request.POST.get("label", "").strip()[:64]
            device.save(update_fields=["label"])
        else:
            return HttpResponseBadRequest()
        return redirect("oauth2_provider:devices")
    return render(request, "coordination/sync_devices.html", {
        "devices": active.select_related("last_qso").order_by("-seen"),
        "available": package().is_file(),
    })
