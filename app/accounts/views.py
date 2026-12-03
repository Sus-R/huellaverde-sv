from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods
from rest_framework.authtoken.models import Token

from . import mfa
from .forms import LoginForm, OrganizationSignupForm, TOTPForm, VolunteerSignupForm
from .models import User

MAX_ATTEMPTS = 5
LOCK_SECONDS = 15 * 60


def _client_ip(request):
    # El ALB agrega la IP real del visitante al final de X-Forwarded-For y Nginx agrega la del ALB.
    # Se toma la penúltima: lo que venga antes lo pudo escribir el propio visitante.
    ips = [ip.strip() for ip in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if ip.strip()]
    if len(ips) >= 2:
        return ips[-2]
    return ips[0] if ips else request.META.get("REMOTE_ADDR", "")


def _safe_next(request, default="activities:dashboard"):
    nxt = request.POST.get("next") or request.GET.get("next")
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return nxt
    return default


def signup(request):
    form = VolunteerSignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        messages.success(request, "¡Bienvenido! Ya puedes inscribirte en actividades.")
        return redirect("activities:list")
    return render(request, "accounts/signup.html", {"form": form, "kind": "volunteer"})


def signup_organization(request):
    form = OrganizationSignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(
            request,
            "Registro recibido. Un administrador verificará la organización. "
            "Al iniciar sesión deberás activar la verificación en dos pasos (MFA).",
        )
        return redirect("accounts:login")
    return render(request, "accounts/signup.html", {"form": form, "kind": "organization"})


@require_http_methods(["GET", "POST"])
def login_view(request):
    form = LoginForm(request.POST or None)
    nxt = request.POST.get("next") or request.GET.get("next", "")
    if request.method == "POST" and form.is_valid():
        ident = form.cleaned_data["username"].strip()
        lock_key = f"login-fail:{ident.lower()}:{_client_ip(request)}"
        if cache.get(lock_key, 0) >= MAX_ATTEMPTS:
            messages.error(request, "Demasiados intentos fallidos. Espera 15 minutos.")
            return render(request, "accounts/login.html", {"form": form, "next": nxt})

        username = ident
        if "@" in ident:
            match = User.objects.filter(email__iexact=ident).first()
            username = match.username if match else ident
        user = authenticate(request, username=username, password=form.cleaned_data["password"])
        if user is None:
            try:
                cache.incr(lock_key)
            except ValueError:
                cache.set(lock_key, 1, LOCK_SECONDS)
            messages.error(request, "Usuario o contraseña incorrectos.")
            return render(request, "accounts/login.html", {"form": form, "next": nxt})

        cache.delete(lock_key)
        if user.mfa_enabled:
            # Paso 2: todavía no se inicia la sesión, solo se recuerda quién pasó el paso 1
            request.session[mfa.SESSION_PENDING_USER] = user.pk
            request.session[mfa.SESSION_PENDING_BACKEND] = user.backend
            request.session["mfa_next"] = _safe_next(request, "")
            return redirect("accounts:mfa_verify")

        login(request, user)
        if user.mfa_required:
            messages.info(request, "Tu rol requiere verificación en dos pasos. Configúrala para continuar.")
            return redirect("accounts:mfa_setup")
        return redirect(_safe_next(request))
    return render(request, "accounts/login.html", {"form": form, "next": nxt})


@require_http_methods(["GET", "POST"])
def mfa_verify(request):
    user_id = request.session.get(mfa.SESSION_PENDING_USER)
    if not user_id:
        return redirect("accounts:login")
    user = User.objects.filter(pk=user_id, is_active=True).first()
    if user is None:
        return redirect("accounts:login")

    form = TOTPForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        lock_key = f"mfa-fail:{user.pk}"
        if cache.get(lock_key, 0) >= MAX_ATTEMPTS:
            messages.error(request, "Demasiados códigos incorrectos. Espera 15 minutos.")
        elif mfa.verify(user.mfa_secret, form.cleaned_data["code"]):
            backend = request.session.get(mfa.SESSION_PENDING_BACKEND)
            nxt = request.session.get("mfa_next") or "activities:dashboard"
            login(request, user, backend=backend)  # rota el id de sesión
            request.session[mfa.SESSION_VERIFIED] = True
            cache.delete(lock_key)
            messages.success(request, "Verificación en dos pasos correcta.")
            return redirect(nxt)
        else:
            try:
                cache.incr(lock_key)
            except ValueError:
                cache.set(lock_key, 1, LOCK_SECONDS)
            messages.error(request, "Código incorrecto o vencido.")
    return render(request, "accounts/mfa_verify.html", {"form": form, "pending_user": user})


@login_required
@require_http_methods(["GET", "POST"])
def mfa_setup(request):
    user = request.user
    secret = request.session.get("mfa_setup_secret")
    if not secret:
        secret = mfa.new_secret()
        request.session["mfa_setup_secret"] = secret
    form = TOTPForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if mfa.verify(secret, form.cleaned_data["code"]):
            user.mfa_secret = secret
            user.mfa_enabled = True
            user.save(update_fields=["mfa_secret", "mfa_enabled"])
            request.session.pop("mfa_setup_secret", None)
            request.session[mfa.SESSION_VERIFIED] = True
            messages.success(request, "MFA activado. Desde ahora pediremos el código al iniciar sesión.")
            return redirect(_safe_next(request))
        messages.error(request, "El código no coincide. Revisa la hora de tu celular e inténtalo de nuevo.")
    uri = mfa.provisioning_uri(user, secret)
    return render(
        request,
        "accounts/mfa_setup.html",
        {"form": form, "qr": mfa.qr_svg_data_uri(uri), "secret": secret, "next": request.GET.get("next", "")},
    )


@require_http_methods(["GET", "POST"])
def logout_view(request):
    logout(request)
    messages.info(request, "Sesión cerrada.")
    return redirect("activities:home")


@login_required
def profile(request):
    token = None
    if request.method == "POST" and request.POST.get("action") == "token":
        # Se muestra una sola vez; generar uno nuevo invalida el anterior
        Token.objects.filter(user=request.user).delete()
        token = Token.objects.create(user=request.user).key
        messages.success(request, "Token generado. Cópialo ahora: no se volverá a mostrar.")
    has_token = Token.objects.filter(user=request.user).exists()
    return render(request, "accounts/profile.html", {"token": token, "has_token": has_token})
