from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.http import Http404
from django.urls import path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from . import views


def solo_administradores(view):
    """La documentación interactiva (Swagger) y el esquema OpenAPI solo los ve el administrador.

    Al público no se le muestra el mapa de la API: quien no ha iniciado sesión va al login
    (que exige MFA para administradores) y cualquier otro rol recibe 404, como si no existiera.
    Los endpoints siguen protegidos por token, permisos por rol, límite de peticiones y el WAF.
    """
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not request.user.is_platform_admin:
            raise Http404
        return view(request, *args, **kwargs)
    return wrapper


urlpatterns = [
    path("auth/token/", views.TokenView.as_view(), name="api-token"),
    path("activities/", views.ActivityListCreate.as_view(), name="api-activities"),
    path("activities/<int:pk>/enroll/", views.enroll, name="api-enroll"),
    path("attendance/check/", views.attendance_check, name="api-attendance"),
    path("students/<str:student_id>/hours/", views.student_hours, name="api-student-hours"),
    path("certificates/<str:code>/verify/", views.certificate_verify, name="api-cert-verify"),
    path("impact/", views.impact, name="api-impact"),
    path("health/", views.health, name="api-health"),
    path("schema/", solo_administradores(SpectacularAPIView.as_view(permission_classes=[])), name="api-schema"),
    path("docs/", solo_administradores(SpectacularSwaggerView.as_view(url_name="api-schema", permission_classes=[])), name="api-docs"),
]
