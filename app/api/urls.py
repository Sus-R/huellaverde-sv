from django.urls import path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from . import views

urlpatterns = [
    path("auth/token/", views.TokenView.as_view(), name="api-token"),
    path("activities/", views.ActivityListCreate.as_view(), name="api-activities"),
    path("activities/<int:pk>/enroll/", views.enroll, name="api-enroll"),
    path("attendance/check/", views.attendance_check, name="api-attendance"),
    path("students/<str:student_id>/hours/", views.student_hours, name="api-student-hours"),
    path("certificates/<str:code>/verify/", views.certificate_verify, name="api-cert-verify"),
    path("impact/", views.impact, name="api-impact"),
    path("health/", views.health, name="api-health"),
    path("schema/", SpectacularAPIView.as_view(permission_classes=[]), name="api-schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="api-schema", permission_classes=[]), name="api-docs"),
]
