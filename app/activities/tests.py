"""Pruebas de punta a punta del flujo principal (python manage.py test)."""
from datetime import timedelta
from decimal import Decimal

import pyotp
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.authtoken.models import Token

from accounts.models import Organization, User
from activities import services
from activities.models import Activity, Enrollment

PWD = "ClaveDePrueba-2026"


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class FlowTests(TestCase):
    def setUp(self):
        self.uni = Organization.objects.create(name="Uni Test", kind="UNIVERSITY", verified=True)
        self.other_uni = Organization.objects.create(name="Otra Uni", kind="UNIVERSITY", verified=True)
        self.ngo = Organization.objects.create(name="ONG Test", kind="NGO", verified=True)
        self.ngo_user = User.objects.create_user("ong", "ong@x.sv", PWD, role="NGO", organization=self.ngo)
        self.coord = User.objects.create_user("coord", "c@x.sv", PWD, role="COORDINATOR", organization=self.uni)
        self.other_coord = User.objects.create_user("coord2", "c2@x.sv", PWD, role="COORDINATOR", organization=self.other_uni)
        self.student = User.objects.create_user("est", "e@x.sv", PWD, role="VOLUNTEER", organization=self.uni,
                                                first_name="Ana", last_name="Pérez", student_id="AP001")
        now = timezone.now()
        self.activity = Activity.objects.create(
            organization=self.ngo, created_by=self.ngo_user, title="Limpieza de prueba", kind="BEACH",
            description="d", starts_at=now - timedelta(minutes=30), ends_at=now + timedelta(hours=4),
            place_name="Playa", latitude=Decimal("13.4930"), longitude=Decimal("-89.3830"), capacity=2, hours=Decimal("4"),
        )

    def _mfa_login(self, user):
        secret = pyotp.random_base32()
        user.mfa_secret, user.mfa_enabled = secret, True
        user.save()
        r = self.client.post(reverse("accounts:login"), {"username": user.username, "password": PWD})
        self.assertRedirects(r, reverse("accounts:mfa_verify"), fetch_redirect_response=False)
        r = self.client.post(reverse("accounts:mfa_verify"), {"code": pyotp.TOTP(secret).now()})
        self.assertEqual(r.status_code, 302)

    # ---------- públicas
    def test_public_pages(self):
        for name in ["activities:home", "activities:list", "activities:impact", "activities:verify", "accounts:login", "accounts:signup"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        self.assertEqual(self.client.get(self.activity.get_absolute_url()).status_code, 200)
        # la documentación de la API no es pública
        self.assertNotContains(self.client.get(reverse("activities:home")), "/api/v1/docs/")
        r = self.client.get("/api/v1/docs/")
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("accounts:login"), r["Location"])
        self.assertEqual(self.client.get("/api/v1/schema/").status_code, 302)

    def test_api_docs_solo_administrador(self):
        self._mfa_login(self.ngo_user)
        self.assertEqual(self.client.get("/api/v1/docs/").status_code, 404)
        self.assertEqual(self.client.get("/api/v1/schema/").status_code, 404)
        self.client.logout()
        admin = User.objects.create_user("adm", "adm@x.sv", PWD, role="ADMIN")
        self._mfa_login(admin)
        self.assertEqual(self.client.get("/api/v1/docs/").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/schema/").status_code, 200)
        self.assertContains(self.client.get(reverse("activities:home")), "/api/v1/docs/")

    def test_health_ignores_host(self):
        r = self.client.get("/api/v1/health/", HTTP_HOST="10.0.1.25")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["database"])

    def test_health_stays_up_when_database_fails(self):
        # RDS es compartida: si falla, el ALB no debe sacar a todas las instancias
        from unittest import mock
        with mock.patch("config.middleware.connection") as conn:
            conn.cursor.side_effect = Exception("RDS caida")
            r = self.client.get("/api/v1/health/", HTTP_HOST="10.0.1.25")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "degraded")
        self.assertFalse(r.json()["database"])

    # ---------- MFA
    def test_ngo_without_mfa_is_forced_to_setup(self):
        self.client.post(reverse("accounts:login"), {"username": "ong", "password": PWD})
        r = self.client.get(reverse("activities:ngo_panel"))
        self.assertTrue(r["Location"].startswith(reverse("accounts:mfa_setup")))

    def test_mfa_wrong_code_rejected(self):
        self.ngo_user.mfa_secret, self.ngo_user.mfa_enabled = pyotp.random_base32(), True
        self.ngo_user.save()
        self.client.post(reverse("accounts:login"), {"username": "ong", "password": PWD})
        self.client.post(reverse("accounts:mfa_verify"), {"code": "000000"})
        r = self.client.get(reverse("activities:ngo_panel"))
        self.assertNotEqual(r.status_code, 200)

    def test_mfa_setup_flow(self):
        self.client.post(reverse("accounts:login"), {"username": "ong", "password": PWD})
        self.client.get(reverse("accounts:mfa_setup"))
        secret = self.client.session["mfa_setup_secret"]
        self.client.post(reverse("accounts:mfa_setup"), {"code": pyotp.TOTP(secret).now()})
        self.assertEqual(self.client.get(reverse("activities:ngo_panel")).status_code, 200)

    # ---------- flujo completo
    def test_full_flow(self):
        # inscripción
        self.client.login(username="est", password=PWD)
        r = self.client.post(reverse("activities:enroll", args=[self.activity.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Enrollment.objects.filter(volunteer=self.student, activity=self.activity).exists())
        # la ONG genera el QR
        self.client.logout()
        self._mfa_login(self.ngo_user)
        r = self.client.get(reverse("activities:qr_token", args=[self.activity.pk, "in"]))
        token = r.json()["token"]
        self.assertTrue(r.json()["qr"].startswith("data:image/svg+xml"))
        # el estudiante escanea (cerca del lugar)
        self.client.logout()
        self.client.login(username="est", password=PWD)
        self.client.get(reverse("activities:checkin") + "?t=" + token)
        r = self.client.post(reverse("activities:checkin"), {"lat": 13.4931, "lng": -89.3829}, content_type="application/json")
        self.assertTrue(r.json()["ok"], r.json())
        e = Enrollment.objects.get(volunteer=self.student)
        self.assertIsNotNone(e.check_in_at)
        self.assertLess(e.check_in_distance_m, 50)
        # la ONG valida y registra resultados
        self.client.logout()
        self._mfa_login(self.ngo_user)
        self.client.post(reverse("activities:manage", args=[self.activity.pk]), {"action": "validate", "enrollment": [e.pk], f"hours_{e.pk}": "3.5"})
        e.refresh_from_db()
        self.assertTrue(e.validated)
        self.assertEqual(e.hours_awarded, Decimal("3.5"))
        self.client.post(reverse("activities:manage", args=[self.activity.pk]), {"action": "result", "waste_kg": "120", "recyclable_kg": "40", "trees_planted": "0", "area_m2": "500", "notes": ""})
        self.assertEqual(services.compute_impact()["waste_kg"], 120.0)
        # certificado PDF y verificación pública
        self.client.logout()
        self.client.login(username="est", password=PWD)
        r = self.client.get(reverse("activities:certificate", args=[e.pk]))
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertTrue(r.content.startswith(b"%PDF"))
        code = e.certificate.code
        self.assertEqual(self.client.get(reverse("activities:verify_code", args=[code])).status_code, 200)
        altered = code[:-1] + ("A" if code[-1] != "A" else "B")
        self.assertEqual(self.client.get(reverse("activities:verify_code", args=[altered])).status_code, 404)
        r = self.client.get(f"/api/v1/certificates/{code}/verify/")
        self.assertTrue(r.json()["valid"])
        # alterar las horas en la base de datos invalida la firma
        cert = e.certificate
        cert.hours = Decimal("40")
        cert.save()
        self.assertFalse(services.verify_certificate(code)[1])

    def test_checkin_too_far(self):
        Enrollment.objects.create(activity=self.activity, volunteer=self.student)
        token = services.make_qr_token(self.activity, "in")
        with self.assertRaises(services.CheckinError):
            services.register_attendance(self.student, token=token, lat=13.70, lng=-89.20)  # San Salvador, ~25 km

    def test_expired_qr_rejected(self):
        Enrollment.objects.create(activity=self.activity, volunteer=self.student)
        token = services.make_qr_token(self.activity, "in")
        with override_settings(QR_TOKEN_MAX_AGE=-1):
            with self.assertRaises(services.CheckinError):
                services.register_attendance(self.student, token=token)

    def test_capacity(self):
        for i in range(2):
            u = User.objects.create_user(f"v{i}", f"v{i}@x.sv", PWD, role="VOLUNTEER")
            services.enroll(u, self.activity)
        with self.assertRaises(services.EnrollError):
            services.enroll(self.student, self.activity)

    # ---------- API y aislamiento entre universidades
    def test_api_student_hours_isolated(self):
        e = Enrollment.objects.create(activity=self.activity, volunteer=self.student, check_in_at=timezone.now())
        services.validate_enrollment(e, self.ngo_user, hours=4)
        tok = Token.objects.create(user=self.coord).key
        r = self.client.get("/api/v1/students/AP001/hours/", HTTP_AUTHORIZATION=f"Token {tok}")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["total_hours"], "4.0")
        tok2 = Token.objects.create(user=self.other_coord).key
        r = self.client.get("/api/v1/students/AP001/hours/", HTTP_AUTHORIZATION=f"Token {tok2}")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.client.get("/api/v1/students/AP001/hours/").status_code, 401)

    def test_api_activities_and_token(self):
        r = self.client.get("/api/v1/activities/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["count"], 1)
        r = self.client.post("/api/v1/auth/token/", {"username": "est", "password": PWD})
        self.assertIn("token", r.json())
        r = self.client.post("/api/v1/auth/token/", {"username": "ong", "password": PWD})
        self.assertEqual(r.status_code, 403)  # cuentas con MFA no obtienen token solo con contraseña

    def test_coordinator_cannot_see_other_university(self):
        self._mfa_login(self.other_coord)
        r = self.client.get(reverse("activities:coordinator_student", args=[self.student.pk]))
        self.assertEqual(r.status_code, 403)

    def test_login_lockout(self):
        for _ in range(5):
            self.client.post(reverse("accounts:login"), {"username": "est", "password": "mala"})
        r = self.client.post(reverse("accounts:login"), {"username": "est", "password": PWD})
        self.assertContains(r, "Demasiados intentos")


class InfraTests(TestCase):
    def test_client_ip_behind_alb(self):
        from django.test import RequestFactory
        from accounts.views import _client_ip
        rf = RequestFactory()
        # el visitante intenta falsificar su IP; el ALB agrega la real y Nginx la del ALB
        r = rf.get("/", HTTP_X_FORWARDED_FOR="1.1.1.1, 200.85.10.4, 10.20.1.15")
        self.assertEqual(_client_ip(r), "200.85.10.4")


class InstitucionesTests(TestCase):
    def test_registro_lista_instituciones_de_el_salvador(self):
        r = self.client.get(reverse("accounts:signup"))
        html = r.content.decode()
        for nombre in ("Universidad de El Salvador (UES)", "Universidad Centroamericana José Simeón Cañas (UCA)",
                       "Universidad Don Bosco (UDB)", "Instituto Tecnológico de Usulután (ITU)"):
            self.assertIn(nombre, html)
        self.assertGreaterEqual(Organization.objects.filter(kind="UNIVERSITY", verified=True).count(), 41)

    def test_coordinador_no_puede_reclamar_universidad_existente(self):
        from accounts.forms import OrganizationSignupForm
        f = OrganizationSignupForm(data={"org_name": "Universidad Don Bosco", "org_kind": "UNIVERSITY",
                                         "org_description": "x", "first_name": "A", "last_name": "B",
                                         "username": "falso", "email": "f@x.sv",
                                         "password1": "Clave-Segura-123", "password2": "Clave-Segura-123"})
        self.assertFalse(f.is_valid())
        self.assertIn("org_name", f.errors)
