from django.urls import path

from . import views

app_name = "activities"

urlpatterns = [
    path("", views.home, name="home"),
    path("acerca/", views.about, name="about"),
    path("actividades/", views.activity_list, name="list"),
    path("actividades/<int:pk>/", views.activity_detail, name="detail"),
    path("actividades/<int:pk>/inscribirme/", views.enroll, name="enroll"),
    path("actividades/<int:pk>/cancelar/", views.cancel_enrollment, name="cancel"),
    path("impacto/", views.impact, name="impact"),
    path("verificar/", views.verify, name="verify"),
    path("verificar/<str:code>/", views.verify_code, name="verify_code"),
    path("asistencia/", views.checkin, name="checkin"),
    path("panel/", views.dashboard, name="dashboard"),
    path("panel/certificado/<int:enrollment_id>/", views.certificate_download, name="certificate"),
    # ONG
    path("ong/", views.ngo_panel, name="ngo_panel"),
    path("ong/actividades/nueva/", views.activity_create, name="create"),
    path("ong/actividades/<int:pk>/editar/", views.activity_create, name="edit"),
    path("ong/actividades/<int:pk>/", views.activity_manage, name="manage"),
    path("ong/actividades/<int:pk>/qr/<str:mode>/", views.qr_display, name="qr"),
    path("ong/actividades/<int:pk>/qr/<str:mode>/token/", views.qr_token, name="qr_token"),
    path("ong/geocodificar/", views.geocode, name="geocode"),
    # Coordinador
    path("universidad/", views.coordinator_panel, name="coordinator_panel"),
    path("universidad/estudiantes/<int:user_id>/", views.coordinator_student, name="coordinator_student"),
    # Administrador
    path("administracion/", views.admin_panel, name="admin_panel"),
]
