"""Lógica de negocio: QR rotativo, asistencia, validación, certificados, impacto y APIs externas."""
import hashlib
import hmac
import io
import logging
from decimal import Decimal

import requests
from django.conf import settings
from django.core import signing
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone
from django.utils.crypto import get_random_string

from accounts.models import Organization, User

from .models import Activity, ActivityResult, Certificate, Enrollment, haversine_m

log = logging.getLogger(__name__)

QR_SALT = "huellaverde.attendance"
IMPACT_CACHE_KEY = "impact:v1"
ACTIVITY_LIST_CACHE_KEY = "activities:open:v1"


# ---------------------------------------------------------------- QR rotativo
def make_qr_token(activity, mode):
    """Token firmado (HMAC con SECRET_KEY) con la actividad, el modo y la hora.

    Cambia cada pocos segundos y vence en QR_TOKEN_MAX_AGE, así una foto del QR
    enviada por WhatsApp ya no sirve cuando llega.
    """
    assert mode in ("in", "out")
    return signing.TimestampSigner(salt=QR_SALT).sign_object({"a": activity.pk, "m": mode, "n": get_random_string(6)})


class CheckinError(Exception):
    pass


TICKET_SALT = QR_SALT + ".ticket"
TICKET_MAX_AGE = 300


def qr_to_ticket(token):
    """Al escanear un QR vigente se entrega un 'ticket' de 5 minutos.

    Así, si el estudiante tiene que iniciar sesión o el GPS tarda, no pierde el
    escaneo; pero el QR original (lo que se podría compartir) sigue durando 30 s.
    """
    activity_id, mode = read_qr_token(token)
    return signing.TimestampSigner(salt=TICKET_SALT).sign_object({"a": activity_id, "m": mode})


def read_ticket(ticket):
    try:
        data = signing.TimestampSigner(salt=TICKET_SALT).unsign_object(ticket, max_age=TICKET_MAX_AGE)
    except signing.SignatureExpired:
        raise CheckinError("Pasaron más de 5 minutos desde que escaneaste. Escanea el QR de nuevo.")
    except signing.BadSignature:
        raise CheckinError("Código inválido.")
    return data["a"], data["m"]


def read_qr_token(token):
    try:
        data = signing.TimestampSigner(salt=QR_SALT).unsign_object(token, max_age=settings.QR_TOKEN_MAX_AGE)
    except signing.SignatureExpired:
        raise CheckinError("El código QR venció. Escanea el código que está en pantalla ahora.")
    except signing.BadSignature:
        raise CheckinError("Código QR inválido.")
    return data["a"], data["m"]


@transaction.atomic
def register_attendance(user, token=None, lat=None, lng=None, ticket=None):
    activity_id, mode = read_ticket(ticket) if ticket else read_qr_token(token)
    try:
        enrollment = (
            Enrollment.objects.select_for_update()
            .select_related("activity")
            .get(activity_id=activity_id, volunteer=user, status=Enrollment.Status.ENROLLED)
        )
    except Enrollment.DoesNotExist:
        raise CheckinError("No estás inscrito en esta actividad.")

    activity = enrollment.activity
    now = timezone.now()
    margin = timezone.timedelta(hours=2)
    if not (activity.starts_at - margin <= now <= activity.ends_at + margin):
        raise CheckinError("La asistencia solo se puede registrar el día y hora de la actividad.")

    distance = None
    if lat is not None and lng is not None:
        distance = haversine_m(lat, lng, activity.latitude, activity.longitude)
        if distance > settings.CHECKIN_MAX_DISTANCE_M:
            raise CheckinError(
                f"Estás a {distance} m del lugar de la actividad. Debes estar a menos de "
                f"{settings.CHECKIN_MAX_DISTANCE_M} m para registrar asistencia."
            )

    if mode == "in":
        if enrollment.check_in_at:
            return enrollment, "Ya tenías registrada tu entrada."
        enrollment.check_in_at = now
        enrollment.check_in_lat, enrollment.check_in_lng = lat, lng
        enrollment.check_in_distance_m = distance
        msg = "¡Entrada registrada! Recuerda escanear el QR de salida al terminar."
    else:
        if not enrollment.check_in_at:
            raise CheckinError("Primero debes registrar tu entrada.")
        enrollment.check_out_at = now
        enrollment.check_out_lat, enrollment.check_out_lng = lat, lng
        msg = "¡Salida registrada! La ONG validará tus horas."
    enrollment.save()
    return enrollment, msg


# ---------------------------------------------------------------- inscripción
class EnrollError(Exception):
    pass


@transaction.atomic
def enroll(user, activity):
    activity = Activity.objects.select_for_update().get(pk=activity.pk)
    if not user.is_volunteer:
        raise EnrollError("Solo los voluntarios pueden inscribirse.")
    if not activity.is_open:
        raise EnrollError("La actividad ya no recibe inscripciones.")
    existing = Enrollment.objects.filter(activity=activity, volunteer=user).first()
    if existing and existing.status == Enrollment.Status.ENROLLED:
        raise EnrollError("Ya estás inscrito.")
    if activity.spots_left <= 0:
        raise EnrollError("La actividad no tiene cupo disponible.")
    if existing:
        existing.status = Enrollment.Status.ENROLLED
        existing.save(update_fields=["status"])
        enrollment = existing
    else:
        enrollment = Enrollment.objects.create(activity=activity, volunteer=user)
    invalidate_public_caches()
    transaction.on_commit(lambda: send_enrollment_email(enrollment))
    return enrollment


def send_enrollment_email(enrollment):
    from django.core.mail import send_mail

    a = enrollment.activity
    user = enrollment.volunteer
    if not user.email:
        return
    local = timezone.localtime(a.starts_at)
    body = (
        f"Hola {user.first_name or user.username}:\n\n"
        f"Tu inscripción en «{a.title}» está confirmada.\n"
        f"Fecha: {local:%d/%m/%Y} a las {local:%H:%M}\n"
        f"Lugar: {a.place_name}\n"
        f"Punto de reunión: {a.meeting_point or 'se indicará en el sitio'}\n"
        f"Qué llevar: {a.what_to_bring or 'agua, gorra y bloqueador'}\n\n"
        f"Al llegar, escanea con tu celular el código QR que mostrará la ONG.\n"
        f"Detalles: {settings.SITE_URL}{a.get_absolute_url()}\n\n— Huella Verde SV"
    )
    try:
        send_mail(f"Inscripción confirmada: {a.title}", body, None, [user.email], fail_silently=False)
    except Exception:  # el correo nunca debe tumbar la inscripción
        log.exception("No se pudo enviar el correo de inscripción")


# ---------------------------------------------------------------- validación
@transaction.atomic
def validate_enrollment(enrollment, by_user, hours=None, approve=True):
    if approve:
        enrollment.validated = True
        enrollment.hours_awarded = Decimal(str(hours)) if hours is not None else enrollment.suggested_hours()
        enrollment.validated_by = by_user
        enrollment.validated_at = timezone.now()
    else:
        enrollment.validated = False
        enrollment.hours_awarded = Decimal("0")
    enrollment.save()
    invalidate_public_caches()
    return enrollment


def manual_checkin(enrollment):
    """Plan B si falla la cámara o el GPS: la ONG marca la asistencia (queda registrado)."""
    if not enrollment.check_in_at:
        enrollment.check_in_at = timezone.now()
        enrollment.manual_checkin = True
        enrollment.save()
    return enrollment


# ---------------------------------------------------------------- certificados
def _sign(code, hours, volunteer_id, activity_id):
    msg = f"{code}|{hours}|{volunteer_id}|{activity_id}".encode()
    return hmac.new(settings.SECRET_KEY.encode(), msg, hashlib.sha256).hexdigest()


def get_or_issue_certificate(enrollment):
    if not enrollment.validated:
        raise ValueError("La asistencia aún no fue validada por la ONG.")
    cert = getattr(enrollment, "certificate", None)
    if cert is None:
        cert = Certificate(enrollment=enrollment, hours=enrollment.hours_awarded)
        cert.signature = _sign(cert.code, cert.hours, enrollment.volunteer_id, enrollment.activity_id)
        cert.save()
    return cert


def verify_certificate(code):
    """Devuelve (certificado, válido). Un código alterado no existe o no coincide con su firma."""
    code = (code or "").strip().upper()
    cert = (
        Certificate.objects.select_related("enrollment__volunteer__organization", "enrollment__activity__organization")
        .filter(code=code)
        .first()
    )
    if cert is None:
        return None, False
    e = cert.enrollment
    ok = (
        not cert.revoked
        and e.validated
        and hmac.compare_digest(cert.signature, _sign(cert.code, cert.hours, e.volunteer_id, e.activity_id))
    )
    return cert, ok


def certificate_pdf(cert):
    from .pdf import render_certificate

    if cert.pdf:
        try:
            return cert.pdf.read()
        except Exception:
            pass
    data = render_certificate(cert)
    try:
        cert.pdf.save(f"{cert.code}.pdf", ContentFile(data), save=True)  # queda en S3
    except Exception:
        log.exception("No se pudo guardar el PDF del certificado")
    return data


# ---------------------------------------------------------------- impacto (con caché Redis)
def invalidate_public_caches():
    cache.delete_many([IMPACT_CACHE_KEY, ACTIVITY_LIST_CACHE_KEY])


def compute_impact():
    res = ActivityResult.objects.aggregate(
        waste=Sum("waste_kg"), recyclable=Sum("recyclable_kg"), trees=Sum("trees_planted"), area=Sum("area_m2")
    )
    validated = Enrollment.objects.filter(validated=True)
    enrolled = Enrollment.objects.exclude(status=Enrollment.Status.CANCELLED).filter(activity__ends_at__lt=timezone.now())
    by_kind = list(
        ActivityResult.objects.values("activity__kind")
        .annotate(kg=Sum("waste_kg"), trees=Sum("trees_planted"), n=Count("id"))
        .order_by("activity__kind")
    )
    kinds = dict(Activity.Kind.choices)
    by_month = {}
    for e in validated.values("activity__starts_at", "hours_awarded"):
        key = timezone.localtime(e["activity__starts_at"]).strftime("%Y-%m")
        by_month[key] = by_month.get(key, 0) + float(e["hours_awarded"])
    by_department = list(
        ActivityResult.objects.exclude(activity__department="")
        .values("activity__department")
        .annotate(kg=Sum("waste_kg"), trees=Sum("trees_planted"))
        .order_by("-kg")
    )
    enrolled_n = enrolled.count()
    attended_n = validated.count()
    return {
        "waste_kg": float(res["waste"] or 0),
        "recyclable_kg": float(res["recyclable"] or 0),
        "trees_planted": int(res["trees"] or 0),
        "area_m2": int(res["area"] or 0),
        "volunteer_hours": float(validated.aggregate(t=Sum("hours_awarded"))["t"] or 0),
        "active_volunteers": validated.values("volunteer").distinct().count(),
        "activities_done": ActivityResult.objects.count(),
        "attendance_rate": round(attended_n / enrolled_n * 100, 1) if enrolled_n else 0,
        "active_partners": Organization.objects.filter(verified=True)
        .filter(Q(activities__isnull=False) | Q(members__enrollments__validated=True))
        .distinct()
        .count(),
        "by_kind": [
            {"kind": kinds.get(r["activity__kind"], r["activity__kind"]), "waste_kg": float(r["kg"] or 0), "trees": r["trees"] or 0, "activities": r["n"]}
            for r in by_kind
        ],
        "hours_by_month": [{"month": k, "hours": round(v, 1)} for k, v in sorted(by_month.items())],
        "by_department": [
            {"department": r["activity__department"], "waste_kg": float(r["kg"] or 0), "trees": r["trees"] or 0} for r in by_department
        ],
        "generated_at": timezone.now().isoformat(),
    }


def get_impact(request=None, use_cache=True):
    if use_cache:
        data = cache.get(IMPACT_CACHE_KEY)
        if data is not None:
            if request is not None:
                request._hv_cache = "HIT"
            return data
    data = compute_impact()
    cache.set(IMPACT_CACHE_KEY, data, 300)
    if request is not None:
        request._hv_cache = "MISS" if use_cache else "BYPASS"
    return data


def open_activities(request=None, use_cache=True):
    """IDs de actividades abiertas, cacheados 60 s (es la página más visitada los sábados)."""
    if use_cache:
        ids = cache.get(ACTIVITY_LIST_CACHE_KEY)
        if ids is not None:
            if request is not None:
                request._hv_cache = "HIT"
            return Activity.objects.filter(pk__in=ids).select_related("organization").order_by("starts_at")
    ids = list(
        Activity.objects.filter(status=Activity.Status.PUBLISHED, ends_at__gte=timezone.now()).values_list("pk", flat=True)
    )
    cache.set(ACTIVITY_LIST_CACHE_KEY, ids, 60)
    if request is not None:
        request._hv_cache = "MISS" if use_cache else "BYPASS"
    return Activity.objects.filter(pk__in=ids).select_related("organization").order_by("starts_at")


# ---------------------------------------------------------------- APIs externas (OpenStreetMap y Open-Meteo)
def geocode(query):
    """Convierte una dirección en coordenadas con Nominatim (OpenStreetMap). Resultado en caché 1 día."""
    query = (query or "").strip()
    if len(query) < 3:
        return []
    key = "geocode:" + hashlib.sha1(query.lower().encode()).hexdigest()
    cached = cache.get(key)
    if cached is not None:
        return cached
    try:
        r = requests.get(
            "https://nominatim.openstreetmap.org/search",
            params={"q": query, "format": "jsonv2", "countrycodes": "sv", "limit": 5, "addressdetails": 1},
            headers={"User-Agent": settings.NOMINATIM_USER_AGENT, "Accept-Language": "es"},
            timeout=6,
        )
        r.raise_for_status()
        results = [
            {
                "name": x.get("display_name"),
                "lat": float(x["lat"]),
                "lng": float(x["lon"]),
                "department": (x.get("address") or {}).get("state", "").replace("Departamento de ", ""),
            }
            for x in r.json()
        ]
    except Exception:
        log.exception("Fallo al geocodificar")
        return []
    cache.set(key, results, 86400)
    return results


WEATHER_CODES = {
    0: ("Despejado", "☀️"), 1: ("Mayormente despejado", "🌤️"), 2: ("Parcialmente nublado", "⛅"), 3: ("Nublado", "☁️"),
    45: ("Niebla", "🌫️"), 48: ("Niebla", "🌫️"), 51: ("Llovizna", "🌦️"), 53: ("Llovizna", "🌦️"), 55: ("Llovizna", "🌦️"),
    61: ("Lluvia débil", "🌧️"), 63: ("Lluvia", "🌧️"), 65: ("Lluvia fuerte", "🌧️"), 80: ("Chubascos", "🌦️"),
    81: ("Chubascos", "🌧️"), 82: ("Chubascos fuertes", "⛈️"), 95: ("Tormenta", "⛈️"), 96: ("Tormenta", "⛈️"), 99: ("Tormenta", "⛈️"),
}


def weather_for(activity):
    """Pronóstico del día de la actividad con Open-Meteo (gratis, sin llave). Caché 1 hora."""
    day = timezone.localtime(activity.starts_at).date()
    today = timezone.localdate()
    if not (today <= day <= today + timezone.timedelta(days=15)):
        return None
    key = f"weather:{activity.pk}:{day}"
    cached = cache.get(key)
    if cached is not None:
        return cached or None
    try:
        r = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": float(activity.latitude),
                "longitude": float(activity.longitude),
                "daily": "weathercode,temperature_2m_max,temperature_2m_min,precipitation_probability_max,uv_index_max",
                "timezone": "America/El_Salvador",
                "start_date": day.isoformat(),
                "end_date": day.isoformat(),
            },
            timeout=6,
        )
        r.raise_for_status()
        d = r.json()["daily"]
        code = d["weathercode"][0]
        desc, icon = WEATHER_CODES.get(code, ("Pronóstico", "🌡️"))
        data = {
            "desc": desc,
            "icon": icon,
            "tmax": d["temperature_2m_max"][0],
            "tmin": d["temperature_2m_min"][0],
            "rain": d["precipitation_probability_max"][0],
            "uv": d["uv_index_max"][0],
        }
    except Exception:
        log.exception("Fallo al consultar el clima")
        data = {}
    cache.set(key, data, 3600)
    return data or None


def coordinator_students(coordinator):
    """Estudiantes de la universidad del coordinador con sus horas validadas (aislado por universidad)."""
    return (
        User.objects.filter(role=User.Role.VOLUNTEER, organization=coordinator.organization)
        .annotate(
            hours=Sum("enrollments__hours_awarded", filter=Q(enrollments__validated=True)),
            activities_n=Count("enrollments", filter=Q(enrollments__validated=True)),
        )
        .order_by("last_name", "first_name")
    )
