from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("registro/", views.signup, name="signup"),
    path("registro/organizacion/", views.signup_organization, name="signup_org"),
    path("entrar/", views.login_view, name="login"),
    path("salir/", views.logout_view, name="logout"),
    path("mfa/verificar/", views.mfa_verify, name="mfa_verify"),
    path("mfa/configurar/", views.mfa_setup, name="mfa_setup"),
    path("perfil/", views.profile, name="profile"),
]
