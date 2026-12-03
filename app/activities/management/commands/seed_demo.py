"""Datos de demostración realistas (organizaciones ficticias) para la defensa.

La contraseña de las cuentas demo sale de la variable DEMO_PASSWORD, que en AWS
se genera en Secrets Manager: nunca queda escrita en el código.
"""
import os
import random
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import Organization, User
from activities.models import Activity, ActivityResult, Enrollment
from activities import services

PLACES = [
    # (lugar, departamento, lat, lng, tipo)
    ("Playa El Tunco, Tamanique", "La Libertad", 13.4930, -89.3830, "BEACH"),
    ("Playa Las Flores, Acajutla", "Sonsonate", 13.5730, -89.8330, "BEACH"),
    ("Playa San Diego", "La Libertad", 13.4720, -89.2770, "BEACH"),
    ("Costa del Sol, San Luis La Herradura", "La Paz", 13.3200, -88.9600, "BEACH"),
    ("Río Acelhuate, Apopa", "San Salvador", 13.8070, -89.1790, "RIVER"),
    ("Río Sucio, Quezaltepeque", "La Libertad", 13.8340, -89.2720, "RIVER"),
    ("Parque Bicentenario, Antiguo Cuscatlán", "La Libertad", 13.6850, -89.2510, "REFOREST"),
    ("Cerro El Picacho, San Salvador", "San Salvador", 13.7400, -89.2420, "REFOREST"),
    ("Parque Nacional El Imposible", "Ahuachapán", 13.8330, -89.9500, "REFOREST"),
    ("Centro Histórico de San Salvador", "San Salvador", 13.6980, -89.1910, "STREET"),
    ("Plaza Libertad, Santa Ana", "Santa Ana", 13.9940, -89.5590, "RECYCLE"),
    ("Lago de Coatepeque", "Santa Ana", 13.8640, -89.5440, "RIVER"),
]

FIRST = ["Ana", "Carlos", "María", "José", "Gabriela", "Luis", "Sofía", "Diego", "Valeria", "Jorge", "Daniela", "Kevin",
         "Fernanda", "Ricardo", "Andrea", "Mario", "Paola", "Óscar", "Camila", "Eduardo", "Natalia", "Josué", "Alejandra", "Bryan"]
LAST = ["Hernández", "Martínez", "López", "Rivas", "Flores", "Romero", "Alvarado", "Mejía", "Portillo", "Cruz",
        "Ramírez", "Guevara", "Aguilar", "Rodríguez", "Pineda", "Castillo", "Chávez", "Morales"]


class Command(BaseCommand):
    help = "Carga datos de demostración si la base está vacía"

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="Cargar aunque ya existan actividades")

    @transaction.atomic
    def handle(self, *args, **opts):
        password = os.environ.get("DEMO_PASSWORD")
        if not password:
            self.stdout.write(self.style.WARNING("DEMO_PASSWORD no definido: no se crean usuarios demo."))
            return
        if Activity.objects.exists() and not opts["force"]:
            self.stdout.write("Ya hay datos; no se carga la demo.")
            self._ensure_admin(password)
            return
        rnd = random.Random(2026)
        now = timezone.now()

        unis = [
            Organization.objects.get_or_create(name="Universidad Dr. José Matías Delgado", defaults=dict(
                kind="UNIVERSITY", short_name="UJMD", required_hours=500, verified=True, verified_at=now))[0],
            Organization.objects.get_or_create(name="Instituto Tecnológico Demo de Occidente", defaults=dict(
                kind="UNIVERSITY", short_name="ITDO", required_hours=300, verified=True, verified_at=now))[0],
        ]
        ngos = [
            Organization.objects.get_or_create(name="Fundación Mar Limpio SV", defaults=dict(
                kind="NGO", short_name="Mar Limpio", verified=True, verified_at=now,
                description="Limpiezas de playa y monitoreo de residuos marinos en la costa salvadoreña."))[0],
            Organization.objects.get_or_create(name="Red Verde Reforesta", defaults=dict(
                kind="NGO", short_name="Red Verde", verified=True, verified_at=now,
                description="Reforestación con especies nativas en zonas de recarga hídrica."))[0],
        ]
        Organization.objects.get_or_create(name="Colectivo Ríos Vivos (pendiente)", defaults=dict(
            kind="NGO", verified=False, description="Organización recién registrada, pendiente de verificación."))

        def mk(username, role, org=None, first="", last="", student_id=""):
            u, created = User.objects.get_or_create(username=username, defaults=dict(
                role=role, organization=org, first_name=first, last_name=last, student_id=student_id,
                email=f"{username}@demo.huellaverde.sv"))
            if created:
                u.set_password(password)
                u.save()
            return u

        self._ensure_admin(password)
        ngo_users = [mk("ong.marlimpio", "NGO", ngos[0], "Laura", "Menjívar"), mk("ong.redverde", "NGO", ngos[1], "Roberto", "Quintanilla")]
        mk("coord.ujmd", "COORDINATOR", unis[0], "Patricia", "Orellana")
        mk("coord.itdo", "COORDINATOR", unis[1], "Manuel", "Zelaya")
        students = [mk("est.ana", "VOLUNTEER", unis[0], "Ana", "Hernández", "HA2023001"),
                    mk("est.carlos", "VOLUNTEER", unis[0], "Carlos", "Martínez", "MC2022014")]
        for i in range(34):
            f, l = rnd.choice(FIRST), rnd.choice(LAST)
            uni = unis[0] if i % 3 else unis[1]
            students.append(mk(f"est.demo{i:02d}", "VOLUNTEER", uni, f, l, f"{l[:1]}{f[:1]}{2021 + i % 4}{100 + i:03d}"))

        # Actividades pasadas con resultados (alimentan el panel de impacto)
        for i in range(14):
            place, dept, lat, lng, kind = PLACES[i % len(PLACES)]
            ngo_i = 1 if kind == "REFOREST" else 0
            start = (now - timedelta(days=7 * (i + 1) + rnd.randint(0, 3))).replace(hour=7, minute=30, second=0, microsecond=0)
            hours = Decimal(rnd.choice(["4", "5", "6"]))
            a = Activity.objects.create(
                organization=ngos[ngo_i], created_by=ngo_users[ngo_i], kind=kind,
                title=f"{dict(Activity.Kind.choices)[kind]} en {place.split(',')[0]}",
                description="Jornada de voluntariado ambiental con equipo de protección, hidratación y charla de inducción.",
                starts_at=start, ends_at=start + timedelta(hours=float(hours)), place_name=place, department=dept,
                latitude=Decimal(str(lat)), longitude=Decimal(str(lng)), capacity=rnd.randint(25, 60), hours=hours,
                meeting_point="Entrada principal", what_to_bring="Agua, gorra, bloqueador y zapatos cerrados",
                status=Activity.Status.CLOSED,
            )
            volunteers = rnd.sample(students, rnd.randint(10, 24))
            for v in volunteers:
                attended = rnd.random() < 0.86
                e = Enrollment.objects.create(activity=a, volunteer=v)
                if attended:
                    e.check_in_at = start + timedelta(minutes=rnd.randint(0, 25))
                    e.check_out_at = a.ends_at - timedelta(minutes=rnd.randint(0, 20))
                    e.check_in_lat, e.check_in_lng = a.latitude, a.longitude
                    e.check_in_distance_m = rnd.randint(5, 180)
                    e.validated = True
                    e.validated_by = a.created_by
                    e.validated_at = a.ends_at + timedelta(hours=2)
                    e.hours_awarded = e.suggested_hours()
                    e.save()
                    services.get_or_issue_certificate(e)
            n = len(volunteers)
            if kind == "REFOREST":
                ActivityResult.objects.create(activity=a, trees_planted=n * rnd.randint(6, 12), area_m2=n * 80, recorded_by=a.created_by)
            else:
                waste = Decimal(n * rnd.randint(9, 22))
                ActivityResult.objects.create(activity=a, waste_kg=waste, recyclable_kg=(waste * Decimal("0.35")).quantize(Decimal("0.1")),
                                              area_m2=n * 150, recorded_by=a.created_by)

        # Próximas actividades abiertas
        for i in range(7):
            place, dept, lat, lng, kind = PLACES[(i + 3) % len(PLACES)]
            ngo_i = 1 if kind == "REFOREST" else 0
            start = (now + timedelta(days=2 + i * 4)).replace(hour=7, minute=0, second=0, microsecond=0)
            a = Activity.objects.create(
                organization=ngos[ngo_i], created_by=ngo_users[ngo_i], kind=kind,
                title=f"{dict(Activity.Kind.choices)[kind]} en {place.split(',')[0]}",
                description="Te esperamos para cuidar juntos nuestro país. Incluye inducción de seguridad, guantes y bolsas.",
                starts_at=start, ends_at=start + timedelta(hours=5), place_name=place, department=dept,
                latitude=Decimal(str(lat)), longitude=Decimal(str(lng)), capacity=40, hours=Decimal("5"),
                meeting_point="Parqueo principal", what_to_bring="Agua, gorra, bloqueador y zapatos cerrados",
            )
            for v in rnd.sample(students[2:], rnd.randint(5, 18)):
                Enrollment.objects.create(activity=a, volunteer=v)

        services.invalidate_public_caches()
        self.stdout.write(self.style.SUCCESS("Datos de demostración cargados."))

    def _ensure_admin(self, password):
        username = os.environ.get("ADMIN_USERNAME", "admin")
        if not User.objects.filter(username=username).exists():
            User.objects.create_superuser(username=username, email=os.environ.get("ADMIN_EMAIL", "admin@demo.huellaverde.sv"),
                                          password=password, first_name="Administración", last_name="Huella Verde")
