import time

from django.conf import settings
from django.db import connection
from django.http import JsonResponse

HEALTH_PATH = "/api/v1/health/"


class HealthCheckMiddleware:
    """Responde el chequeo de salud del ALB antes de validar el Host.

    El balanceador llama a cada instancia por su IP privada, que no está en
    ALLOWED_HOSTS. Responde 200 mientras el proceso esté vivo, aunque la base
    de datos no conteste: RDS es compartida por todas las instancias, así que
    si su falla volviera "enferma" a cada instancia, el ALB las sacaría a todas
    y el Auto Scaling Group las terminaría, convirtiendo una conmutación de
    RDS de 1 minuto en una caída de varios minutos. El estado de la base se
    informa en el cuerpo ("degraded") para monitoreo.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == HEALTH_PATH:
            db_ok = True
            try:
                with connection.cursor() as cur:
                    cur.execute("SELECT 1")
            except Exception:
                db_ok = False
            data = {
                "status": "ok" if db_ok else "degraded",
                "database": db_ok,
                "instance": settings.INSTANCE_ID,
                "az": settings.INSTANCE_AZ,
            }
            resp = JsonResponse(data, status=200)
            resp["Cache-Control"] = "no-store"
            return resp
        return self.get_response(request)


class ServerTimingMiddleware:
    """Agrega Server-Timing y X-Served-By para medir el efecto de la caché y ver el balanceo."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        start = time.perf_counter()
        response = self.get_response(request)
        ms = (time.perf_counter() - start) * 1000
        response["Server-Timing"] = f'app;dur={ms:.1f};desc="Django"'
        response["X-Served-By"] = f"{settings.INSTANCE_ID} ({settings.INSTANCE_AZ})"
        cache_state = getattr(request, "_hv_cache", None)
        if cache_state:
            response["X-App-Cache"] = cache_state
        return response
