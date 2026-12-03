from decimal import Decimal

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import Sum


class Organization(models.Model):
    class Kind(models.TextChoices):
        NGO = "NGO", "ONG ambiental"
        UNIVERSITY = "UNIVERSITY", "Universidad / institución educativa"

    name = models.CharField("nombre", max_length=150, unique=True)
    kind = models.CharField("tipo", max_length=12, choices=Kind.choices)
    short_name = models.CharField("siglas", max_length=20, blank=True)
    description = models.TextField("descripción", blank=True)
    website = models.URLField("sitio web", blank=True)
    contact_email = models.EmailField("correo de contacto", blank=True)
    required_hours = models.PositiveIntegerField(
        "horas sociales requeridas", default=500, help_text="Solo aplica a universidades"
    )
    verified = models.BooleanField("verificada", default=False)
    verified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "organización"
        verbose_name_plural = "organizaciones"

    def __str__(self):
        return self.short_name or self.name


class User(AbstractUser):
    class Role(models.TextChoices):
        VOLUNTEER = "VOLUNTEER", "Voluntario"
        NGO = "NGO", "ONG"
        COORDINATOR = "COORDINATOR", "Coordinador de universidad"
        ADMIN = "ADMIN", "Administrador"

    # Roles que deben usar MFA obligatoriamente
    MFA_REQUIRED_ROLES = {Role.NGO, Role.COORDINATOR, Role.ADMIN}

    role = models.CharField("rol", max_length=12, choices=Role.choices, default=Role.VOLUNTEER)
    organization = models.ForeignKey(
        Organization,
        verbose_name="organización",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="members",
        help_text="ONG del usuario ONG, o universidad del coordinador/estudiante",
    )
    student_id = models.CharField("carnet", max_length=30, blank=True)
    phone = models.CharField("teléfono", max_length=20, blank=True)
    mfa_secret = models.CharField(max_length=64, blank=True, editable=False)
    mfa_enabled = models.BooleanField("MFA activo", default=False)

    class Meta:
        verbose_name = "usuario"
        verbose_name_plural = "usuarios"

    def save(self, *args, **kwargs):
        if self.is_superuser:
            self.role = self.Role.ADMIN
        super().save(*args, **kwargs)

    @property
    def mfa_required(self):
        return self.role in self.MFA_REQUIRED_ROLES or self.is_staff

    @property
    def is_volunteer(self):
        return self.role == self.Role.VOLUNTEER

    @property
    def is_ngo(self):
        return self.role == self.Role.NGO

    @property
    def is_coordinator(self):
        return self.role == self.Role.COORDINATOR

    @property
    def is_platform_admin(self):
        return self.role == self.Role.ADMIN or self.is_superuser

    def validated_hours(self):
        total = self.enrollments.filter(validated=True).aggregate(t=Sum("hours_awarded"))["t"]
        return total or Decimal("0")

    def display_name(self):
        return self.get_full_name() or self.username
