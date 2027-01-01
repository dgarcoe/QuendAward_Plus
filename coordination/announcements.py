"""Global announcements and per-operator read state, matching QuendAward."""
from django.utils.translation import gettext_lazy as tr
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from .control import require_admin
from .models import Announcement, AnnouncementRead


class AnnouncementForm(forms.ModelForm):
    class Meta:
        model = Announcement
        fields = ['title', 'content']
        labels = {'title': tr('Título'), 'content': tr('Contenido')}
        widgets = {'content': forms.Textarea(attrs={'rows': 5, 'maxlength': 2000})}


def unread_for(user):
    return Announcement.objects.filter(is_active=True).exclude(reads__operator=user)


def notification_context(request):
    if not request.user.is_authenticated or not request.user.is_active:
        return {}
    from .award_access import can_manage, is_admin, visible_awards
    from .models import Award
    managed = Award.objects.all() if is_admin(request.user) else request.user.managed_awards.all()
    available = visible_awards(request.user, include_closed=True)
    pk = request.session.get('current_award_id')
    selected = (available.filter(pk=pk).first() or managed.filter(pk=pk).first()) if pk else None
    if not selected:
        selected = visible_awards(request.user).first() or available.first() or managed.first()
    return {'unread_announcements': unread_for(request.user).count(),
            'has_managed_awards': is_admin(request.user) or managed.exists(),
            'managed_navigation': managed.only('name', 'is_active').order_by('name'),
            'award': selected, 'navigation_award': selected, 'can_manage': bool(selected and can_manage(request.user, selected))}


@login_required
@never_cache
def notifications(request):
    return JsonResponse({'unread': unread_for(request.user).count()})


@login_required
@never_cache
def index(request):
    rows = Announcement.objects.filter(is_active=True).annotate(
        is_read=Exists(AnnouncementRead.objects.filter(announcement_id=OuterRef('pk'), operator=request.user)))
    return render(request, 'coordination/announcements.html', {
        'tab': 'announcements', 'page_obj': Paginator(rows, 20).get_page(request.GET.get('page'))})


@login_required
@require_POST
@transaction.atomic
def mark_read(request, pk=None):
    rows = Announcement.objects.filter(is_active=True)
    if pk is not None:
        row = get_object_or_404(rows, pk=pk)
        AnnouncementRead.objects.get_or_create(announcement=row, operator=request.user)
    else:
        AnnouncementRead.objects.bulk_create([
            AnnouncementRead(announcement_id=pk, operator=request.user)
            for pk in unread_for(request.user).values_list('pk', flat=True)
        ], ignore_conflicts=True)
    return redirect('announcements')


@login_required
@never_cache
def manage(request):
    require_admin(request.user)
    form = AnnouncementForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        row = form.save(commit=False)
        row.created_by = request.user.username
        row.save()
        messages.success(request, tr('Anuncio publicado.'))
        return redirect('announcement-manage')
    return render(request, 'coordination/announcement_manage.html', {
        'tab': 'admin', 'section': 'announcements', 'form': form,
        'page_obj': Paginator(Announcement.objects.all(), 20).get_page(request.GET.get('page'))})


@login_required
@require_POST
@transaction.atomic
def action(request, pk, operation):
    require_admin(request.user)
    row = get_object_or_404(Announcement.objects.select_for_update(), pk=pk)
    if operation == 'delete':
        if request.POST.get('confirmed') != '1':
            return render(request, 'coordination/confirm.html', {
                'tab': 'admin', 'title': 'Eliminar anuncio',
                'prompt': f'¿Eliminar «{row.title}» y sus registros de lectura?',
                'cancel_url': reverse('announcement-manage')})
        row.delete()
        messages.success(request, tr('Anuncio eliminado.'))
    elif operation in ('activate', 'deactivate'):
        row.is_active = operation == 'activate'
        row.save(update_fields=['is_active'])
        messages.success(request, tr('Estado del anuncio actualizado.'))
    else:
        from django.http import Http404
        raise Http404
    return redirect('announcement-manage')
