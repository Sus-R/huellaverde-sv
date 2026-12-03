from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import permissions, serializers, status
from rest_framework.authtoken.views import ObtainAuthToken
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.generics import ListCreateAPIView
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from accounts.models import User
from activities import services
from activities.models import Activity

from .serializers import (
    ActivitySerializer,
    CertificateVerifySerializer,
    CheckSerializer,
    EnrollmentSerializer,
    StudentHoursSerializer,
)


class IsVerifiedNGOOrReadOnly(permissions.BasePermission):
    message = "Solo una ONG verificada puede publicar actividades."

    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return True
        u = request.user
        return bool(u and u.is_authenticated and u.is_ngo and u.organization and u.organization.verified)


@extend_schema(tags=["Autenticación"], summary="Obtener token de acceso (usuario y contraseña)")
class TokenView(ObtainAuthToken):
    throttle_classes = [AnonRateThrottle]

    def post(self, request, *args, **kwargs):
        serializer = self.serializer_class(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        if user.mfa_required:
            # Las cuentas con MFA obligatorio generan su token desde el perfil web (después del MFA)
            return Response(
                {"detail": "Esta cuenta usa MFA: genera tu token desde Mi perfil en la web."},
                status=status.HTTP_403_FORBIDDEN,
            )
        from rest_framework.authtoken.models import Token

        token, _ = Token.objects.get_or_create(user=user)
        return Response({"token": token.key, "role": user.role})


@extend_schema(tags=["Actividades"])
class ActivityListCreate(ListCreateAPIView):
    serializer_class = ActivitySerializer
    permission_classes = [IsVerifiedNGOOrReadOnly]

    @extend_schema(
        summary="Listar actividades abiertas",
        parameters=[
            OpenApiParameter("tipo", str, description="BEACH, RIVER, STREET, REFOREST o RECYCLE"),
            OpenApiParameter("departamento", str, description="Ej. La Libertad"),
            OpenApiParameter("desde", str, description="Fecha mínima AAAA-MM-DD"),
        ],
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(summary="Publicar una actividad (ONG verificada)")
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)

    def get_queryset(self):
        qs = services.open_activities(self.request._request)
        p = self.request.query_params
        if p.get("tipo"):
            qs = qs.filter(kind=p["tipo"].upper())
        if p.get("departamento"):
            qs = qs.filter(department__iexact=p["departamento"])
        if p.get("desde"):
            qs = qs.filter(starts_at__date__gte=p["desde"])
        return qs

    def get_permissions(self):
        if self.request.method == "GET":
            return [permissions.AllowAny()]
        return [permissions.IsAuthenticated(), IsVerifiedNGOOrReadOnly()]

    def perform_create(self, serializer):
        serializer.save(organization=self.request.user.organization, created_by=self.request.user)
        services.invalidate_public_caches()


@extend_schema(tags=["Actividades"], summary="Inscribirse en una actividad (voluntario)", request=None, responses=EnrollmentSerializer)
@api_view(["POST"])
def enroll(request, pk):
    activity = get_object_or_404(Activity, pk=pk)
    try:
        e = services.enroll(request.user, activity)
    except services.EnrollError as err:
        return Response({"detail": str(err)}, status=status.HTTP_400_BAD_REQUEST)
    return Response(EnrollmentSerializer(e).data, status=status.HTTP_201_CREATED)


@extend_schema(tags=["Asistencia"], summary="Registrar entrada o salida con el token del QR", request=CheckSerializer, responses=EnrollmentSerializer)
@api_view(["POST"])
def attendance_check(request):
    s = CheckSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    try:
        e, msg = services.register_attendance(request.user, token=s.validated_data["token"], lat=s.validated_data.get("lat"), lng=s.validated_data.get("lng"))
    except services.CheckinError as err:
        return Response({"detail": str(err)}, status=status.HTTP_400_BAD_REQUEST)
    data = EnrollmentSerializer(e).data
    data["message"] = msg
    return Response(data)


@extend_schema(
    tags=["Universidades"],
    summary="Horas validadas de un estudiante (por carnet)",
    description="Para la unidad de proyección social. Un coordinador solo puede consultar estudiantes de su universidad; el estudiante puede consultarse a sí mismo.",
    responses=StudentHoursSerializer,
)
@api_view(["GET"])
def student_hours(request, student_id):
    u = request.user
    qs = User.objects.filter(role=User.Role.VOLUNTEER, student_id=student_id)
    if u.is_coordinator:
        qs = qs.filter(organization=u.organization)
    elif u.is_volunteer:
        qs = qs.filter(pk=u.pk)
    elif not u.is_platform_admin:
        return Response({"detail": "No autorizado."}, status=status.HTTP_403_FORBIDDEN)
    student = get_object_or_404(qs.select_related("organization"))
    enrollments = student.enrollments.filter(validated=True).select_related("activity__organization", "certificate")
    data = {
        "student_id": student.student_id,
        "name": student.get_full_name(),
        "university": str(student.organization or ""),
        "total_hours": student.validated_hours(),
        "required_hours": student.organization.required_hours if student.organization else 500,
        "activities": [
            {
                "activity": e.activity.title,
                "organization": e.activity.organization.name,
                "date": e.activity.starts_at,
                "hours": e.hours_awarded,
                "certificate": getattr(getattr(e, "certificate", None), "code", None),
            }
            for e in enrollments
        ],
    }
    return Response(StudentHoursSerializer(data).data)


@extend_schema(tags=["Certificados"], summary="Verificar un certificado (público)", responses=CertificateVerifySerializer)
@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def certificate_verify(request, code):
    cert, ok = services.verify_certificate(code)
    if cert is None:
        data = {"code": code, "valid": False, "student": None, "activity": None, "organization": None, "hours": None, "issued_at": None}
    else:
        e = cert.enrollment
        data = {
            "code": cert.code,
            "valid": ok,
            "student": e.volunteer.get_full_name(),
            "activity": e.activity.title,
            "organization": e.activity.organization.name,
            "hours": cert.hours,
            "issued_at": cert.issued_at,
        }
    return Response(CertificateVerifySerializer(data).data, status=200 if ok else 404)


@extend_schema(
    tags=["Impacto"],
    summary="Indicadores públicos de impacto ambiental",
    parameters=[OpenApiParameter("nocache", int, description="1 para calcular sin caché (demostración)")],
    responses=inline_serializer("Impact", {"waste_kg": serializers.FloatField(), "trees_planted": serializers.IntegerField(), "volunteer_hours": serializers.FloatField()}),
)
@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def impact(request):
    data = services.get_impact(request._request, use_cache=request.query_params.get("nocache") != "1")
    return Response(data)


@extend_schema(tags=["Operación"], summary="Chequeo de salud para el balanceador", responses=inline_serializer("Health", {"status": serializers.CharField()}))
@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def health(request):  # normalmente lo responde HealthCheckMiddleware; esta vista documenta el endpoint
    return Response({"status": "ok"})
