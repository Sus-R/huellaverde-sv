from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.utils import timezone

from .models import Organization, User


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "verified", "created_at")
    list_filter = ("kind", "verified")
    search_fields = ("name", "short_name")
    actions = ["verify"]

    @admin.action(description="Verificar organizaciones seleccionadas")
    def verify(self, request, queryset):
        n = queryset.update(verified=True, verified_at=timezone.now())
        self.message_user(request, f"{n} organización(es) verificadas.")


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "email", "role", "organization", "mfa_enabled", "is_active")
    list_filter = ("role", "mfa_enabled", "is_active")
    fieldsets = BaseUserAdmin.fieldsets + (
        ("Huella Verde", {"fields": ("role", "organization", "student_id", "phone", "mfa_enabled")}),
    )
    actions = ["reset_mfa"]

    @admin.action(description="Reiniciar MFA (el usuario lo configurará de nuevo)")
    def reset_mfa(self, request, queryset):
        queryset.update(mfa_enabled=False, mfa_secret="")
