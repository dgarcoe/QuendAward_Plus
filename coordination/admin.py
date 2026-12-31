from django.conf import settings
from .services import close_active
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import UserChangeForm, AdminUserCreationForm
from .models import Operator, Award, Reservation, ExternalIdentity
from .forms import AwardForm

class OperatorCreationForm(AdminUserCreationForm):
    class Meta(AdminUserCreationForm.Meta):
        model = Operator
        fields = ("username", "operator_name")

class OperatorChangeForm(UserChangeForm):
    class Meta(UserChangeForm.Meta):
        model = Operator
        fields = "__all__"

@admin.register(Operator)
class OperatorAdmin(UserAdmin):
    def has_add_permission(self, request):
        return not (settings.LDAP_ISSUER or settings.OIDC_ISSUER) and super().has_add_permission(request)

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return fields if request.user.is_superuser else (*fields, "backup_access")

    add_form = OperatorCreationForm
    form = OperatorChangeForm
    fieldsets = UserAdmin.fieldsets + (("Radio", {"fields": ("operator_name", "is_coordinator", "backup_access")}),)
    add_fieldsets = UserAdmin.add_fieldsets + (("Radio", {"fields": ("operator_name", "is_coordinator")}),)
    list_display = ("username", "operator_name", "is_active", "is_superuser")
    actions = ["deactivate"]

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="Dar de baja y liberar reservas activas")
    def deactivate(self, request, queryset):
        from django.db import transaction
        with transaction.atomic():
            users = list(queryset.select_for_update().exclude(pk=request.user.pk))
            for user in users:
                user.is_active = False
                user.save(update_fields=['is_active'])
            close_active(Reservation.objects.filter(operator__in=users), request.user)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not obj.is_active:
            close_active(Reservation.objects.filter(operator=obj), request.user)

@admin.register(Award)
class AwardAdmin(admin.ModelAdmin):
    form = AwardForm

    def has_change_permission(self, request, obj=None):
        return not (obj and obj.finished) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return not (obj and obj.finished) and super().has_delete_permission(request, obj)

    def delete_queryset(self, request, queryset):
        from django.core.exceptions import PermissionDenied
        if any(a.finished for a in queryset.only('end_date', 'time_zone')):
            raise PermissionDenied
        super().delete_queryset(request, queryset)

    list_display = ("name", "is_active", "is_restricted")
    filter_horizontal = ("members", "managers")

@admin.register(Reservation)
class ReservationAdmin(admin.ModelAdmin):
    list_display = ("award", "operator", "band", "mode", "started_at", "ended_at")
    list_filter = ("award", "band", "mode")
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False

admin.site.register(ExternalIdentity)
admin.site.site_header = "QuendAward Plus · Administración"
admin.site.site_title = "QuendAward Plus"
