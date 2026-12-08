from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from .forms import CallsignAuthenticationForm, ReservationForm
from .models import Award, Reservation
from .services import can_manage, release, release_own, require_access, reserve

class OperatorLoginView(LoginView):
    template_name = "registration/login.html"
    authentication_form = CallsignAuthenticationForm
    redirect_authenticated_user = True

@login_required
@never_cache
def dashboard(request):
    awards = Award.objects.filter(is_active=True)
    if not (request.user.is_superuser or request.user.is_coordinator):
        awards = awards.filter(Q(is_restricted=False) | Q(members=request.user) | Q(managers=request.user)).distinct()
    return render(request, "coordination/dashboard.html", {"awards": awards.order_by("name")})

@login_required
@never_cache
def award_detail(request, pk):
    award = get_object_or_404(Award, pk=pk)
    require_access(request.user, award)
    rows = Reservation.objects.filter(award=award, ended_at__isnull=True).select_related("operator")
    history = Reservation.objects.filter(award=award, ended_at__isnull=False).select_related("operator", "released_by")[:20]
    return render(request, "coordination/award.html", {"award": award, "reservations": rows,
        "history": history, "form": ReservationForm(), "can_manage": can_manage(request.user, award)})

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
    return redirect("dashboard")

@login_required
@require_POST
def logout_view(request):
    release_own(request.user)
    logout(request)
    return redirect("login")
