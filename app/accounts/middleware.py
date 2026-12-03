from django.shortcuts import redirect
from django.urls import reverse

from .mfa import SESSION_VERIFIED

ALLOWED_PREFIXES = ("/cuenta/mfa/", "/cuenta/salir/", "/static/", "/media/", "/api/", "/verificar/")


class EnforceMFAMiddleware:
    """ONG, coordinadores y administradores no pueden usar la plataforma sin MFA.

    - Si aún no lo configuraron, se les obliga a configurarlo.
    - Si lo tienen pero la sesión no pasó por el código, se cierra el paso.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and user.mfa_required:
            if not request.path.startswith(ALLOWED_PREFIXES):
                if not user.mfa_enabled:
                    return redirect(reverse("accounts:mfa_setup") + f"?next={request.path}")
                if not request.session.get(SESSION_VERIFIED):
                    return redirect(reverse("accounts:logout"))
        return self.get_response(request)
