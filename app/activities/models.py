import math
import secrets
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from accounts.models import Organization


class Activity(models.Model):
    class Kind(models.TextChoices):
        BEACH = "BEACH", "Limpieza de playa"
        RIVER = "RIVER", "Limpieza de río"
        STREET = "STREET", "Limpieza urbana"
        REFOREST = "REFOREST", "Reforestación"
        RECYCLE = "RECYCLE", "Jornada de reciclaje"

    class Status(models.TextChoices):
        PUBLISHED = "PUBLISHED", "Publicada"
        CLOSED = "CLOSED", "Cerrada"
        HIDDEN = "HIDDEN", "Oculta por moderación"

    KIND_ICONS = {"BEACH": "🌊", "RIVER": "🏞️", "STREET": "🏙️", "REFOREST": "🌳", "RECYCLE": "♻️"}

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="activities", verbose_name="ONG")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    title = models.CharField("título", max_length=140)
    kind = models.CharField("tipo", max_length=10, choices=Kind.choices)
    description = models.TextField("descripción")
    starts_at = models.DateTimeField("inicio")
    ends_at = models.DateTimeField("fin")
    place_name = models.CharField("lugar", max_length=200)
    department = models.CharField("departamento", max_length=40, blank=True)
    latitude = models.DecimalField("latitud", max_digits=9, decimal_places=6)
    longitude = models.DecimalField("longitud", max_digits=9, decimal_places=6)
    capacity = models.PositiveIntegerField("cupo")
    hours = models.DecimalField("horas sociales que otorga", max_digits=4, decimal_places=1)
    meeting_point = models.CharField("punto de reunión", max_length=200, blank=True)
    what_to_bring = models.CharField("qué llevar", max_length=250, blank=True)
    photo = models.ImageField("foto", upload_to="activities/%Y/%m/", blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PUBLISHED)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["starts_at"]
        verbose_name = "actividad"
        verbose_name_plural = "actividades"
        indexes = [models.Index(fields=["status", "starts_at"])]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("activities:detail", args=[self.pk])

    @property
    def icon(self):
        return self.KIND_ICONS.get(self.kind, "🌱")

    @property
    def enrolled_count(self):
        return self.enrollments.filter(status=Enrollment.Status.ENROLLED).count()

    @property
    def spots_left(self):
        return max(self.capacity - self.enrolled_count, 0)

    @property
    def is_upcoming(self):
        return self.ends_at >= timezone.now()

    @property
    def is_open(self):
        return self.status == self.Status.PUBLISHED and self.is_upcoming


class Enrollment(models.Model):
    """Inscripción + asistencia + validación de un voluntario en una actividad."""

    class Status(models.TextChoices):
        ENROLLED = "ENROLLED", "Inscrito"
        CANCELLED = "CANCELLED", "Cancelado"

    activity = models.ForeignKey(Activity, on_delete=models.CASCADE, related_name="enrollments")
    volunteer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="enrollments")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ENROLLED)
    created_at = models.DateTimeField(auto_now_add=True)

    check_in_at = models.DateTimeField("entrada", null=True, blank=True)
    check_in_lat = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    check_in_lng = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    check_in_distance_m = models.PositiveIntegerField(null=True, blank=True)
    check_out_at = models.DateTimeField("salida", null=True, blank=True)
    check_out_lat = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    check_out_lng = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    manual_checkin = models.BooleanField("registro manual por la ONG", default=False)

    validated = models.BooleanField("validada", default=False)
    hours_awarded = models.DecimalField("horas otorgadas", max_digits=4, decimal_places=1, default=Decimal("0"))
    validated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    validated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ("activity", "volunteer")
        ordering = ["-created_at"]
        verbose_name = "inscripción"
        verbose_name_plural = "inscripciones"

    def __str__(self):
        return f"{self.volunteer} → {self.activity}"

    @property
    def attended(self):
        return self.check_in_at is not None

    def suggested_hours(self):
        """Horas reales entre entrada y salida, con tope en las horas de la actividad."""
        if self.check_in_at and self.check_out_at:
            real = Decimal((self.check_out_at - self.check_in_at).total_seconds() / 3600).quantize(Decimal("0.1"))
            return min(real, self.activity.hours)
        return self.activity.hours if self.check_in_at else Decimal("0")


class ActivityResult(models.Model):
    """Resultados ambientales que registra la ONG al cerrar la actividad."""

    activity = models.OneToOneField(Activity, on_delete=models.CASCADE, related_name="result")
    waste_kg = models.DecimalField("kg de residuos recolectados", max_digits=9, decimal_places=1, default=0)
    recyclable_kg = models.DecimalField("kg reciclables", max_digits=9, decimal_places=1, default=0)
    trees_planted = models.PositiveIntegerField("árboles plantados", default=0)
    area_m2 = models.PositiveIntegerField("área intervenida (m²)", default=0)
    notes = models.TextField("observaciones", blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    recorded_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "resultado ambiental"
        verbose_name_plural = "resultados ambientales"


def _new_code():
    # 12 caracteres sin letras confusas (0/O, 1/I): ~60 bits de azar, imposible de adivinar
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    raw = "".join(secrets.choice(alphabet) for _ in range(12))
    return f"HV-{raw[:4]}-{raw[4:8]}-{raw[8:]}"


class Certificate(models.Model):
    code = models.CharField(max_length=20, unique=True, default=_new_code, editable=False)
    enrollment = models.OneToOneField(Enrollment, on_delete=models.PROTECT, related_name="certificate")
    hours = models.DecimalField(max_digits=4, decimal_places=1)
    issued_at = models.DateTimeField(auto_now_add=True)
    signature = models.CharField(max_length=64, editable=False)
    pdf = models.FileField(upload_to="certificates/", blank=True)
    revoked = models.BooleanField(default=False)

    class Meta:
        verbose_name = "certificado"
        verbose_name_plural = "certificados"

    def __str__(self):
        return self.code

    def get_verify_url(self):
        return settings.SITE_URL + reverse("activities:verify_code", args=[self.code])


def haversine_m(lat1, lng1, lat2, lng2):
    """Distancia en metros entre dos coordenadas."""
    r = 6371000
    p1, p2 = math.radians(float(lat1)), math.radians(float(lat2))
    dp = p2 - p1
    dl = math.radians(float(lng2) - float(lng1))
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return int(2 * r * math.asin(math.sqrt(a)))
