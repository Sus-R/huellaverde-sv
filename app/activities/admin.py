from django.contrib import admin

from .models import Activity, ActivityResult, Certificate, Enrollment


class EnrollmentInline(admin.TabularInline):
    model = Enrollment
    extra = 0
    fields = ("volunteer", "status", "check_in_at", "check_out_at", "validated", "hours_awarded")
    readonly_fields = ("check_in_at", "check_out_at")


@admin.register(Activity)
class ActivityAdmin(admin.ModelAdmin):
    list_display = ("title", "organization", "kind", "starts_at", "capacity", "status")
    list_filter = ("kind", "status", "department")
    search_fields = ("title", "place_name")
    inlines = [EnrollmentInline]


@admin.register(ActivityResult)
class ResultAdmin(admin.ModelAdmin):
    list_display = ("activity", "waste_kg", "trees_planted", "recorded_at")


@admin.register(Certificate)
class CertificateAdmin(admin.ModelAdmin):
    list_display = ("code", "enrollment", "hours", "issued_at", "revoked")
    search_fields = ("code",)
    readonly_fields = ("code", "signature", "issued_at")
