import csv
import json
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q, Sum
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from accounts.mfa import qr_svg_data_uri
from accounts.models import Organization, User

from . import services
from .forms import DEPARTMENTS, ActivityForm, ResultForm
from .models import Activity, ActivityResult, Certificate, Enrollment


def role_required(*roles):
    def deco(view):
        @wraps(view)
        @login_required
        def wrapper(request, *args, **kwargs):
            u = request.user
            if u.is_platform_admin or u.role in roles:
                return view(request, *args, **kwargs)
            raise PermissionDenied
        return wrapper
    return deco


ngo_required = role_required(User.Role.NGO)
coordinator_required = role_required(User.Role.COORDINATOR)
admin_required = role_required(User.Role.ADMIN)


def _ngo_activity(request, pk):
    activity = get_object_or_404(Activity.objects.select_related("organization"), pk=pk)
    if not request.user.is_platform_admin and activity.organization_id != request.user.organization_id:
        raise PermissionDenied
    return activity


def _activity_json(a):
    return {
        "id": a.pk, "title": a.title, "kind": a.get_kind_display(), "icon": a.icon,
        "lat": float(a.latitude), "lng": float(a.longitude), "place": a.place_name,
        "date": timezone.localtime(a.starts_at).strftime("%d/%m/%Y %H:%M"),
        "url": a.get_absolute_url(), "org": str(a.organization),
    }


# ----------------------------------------------------------------- público
def home(request):
    impact = services.get_impact(request)
    upcoming = list(services.open_activities(request)[:6])
    return render(request, "activities/home.html", {
        "impact": impact,
        "upcoming": upcoming,
        "map_points": [_activity_json(a) for a in upcoming],
    })


def activity_list(request):
    use_cache = request.GET.get("nocache") != "1"
    qs = services.open_activities(request, use_cache=use_cache)
    kind = request.GET.get("tipo", "")
    dept = request.GET.get("departamento", "")
    if kind:
        qs = qs.filter(kind=kind)
    if dept:
        qs = qs.filter(department=dept)
    activities = list(qs.annotate(n=Count("enrollments", filter=Q(enrollments__status=Enrollment.Status.ENROLLED))))
    for a in activities:
        a.left = max(a.capacity - a.n, 0)
    return render(request, "activities/list.html", {
        "activities": activities,
        "kinds": Activity.Kind.choices,
        "departments": DEPARTMENTS,
        "kind": kind,
        "dept": dept,
        "map_points": [_activity_json(a) for a in activities],
    })


def activity_detail(request, pk):
    a = get_object_or_404(Activity.objects.select_related("organization"), pk=pk)
    if a.status == Activity.Status.HIDDEN and not (request.user.is_authenticated and (request.user.is_platform_admin or request.user.organization_id == a.organization_id)):
        raise PermissionDenied
    enrollment = None
    if request.user.is_authenticated:
        enrollment = Enrollment.objects.filter(activity=a, volunteer=request.user).first()
    return render(request, "activities/detail.html", {
        "a": a,
        "enrollment": enrollment,
        "weather": services.weather_for(a),
        "result": getattr(a, "result", None),
        "map_points": [_activity_json(a)],
    })


def impact(request):
    use_cache = request.GET.get("nocache") != "1"
    data = services.get_impact(request, use_cache=use_cache)
    return render(request, "activities/impact.html", {"impact": data})


def verify(request):
    code = request.GET.get("codigo", "").strip()
    if code:
        return redirect("activities:verify_code", code=code.upper())
    return render(request, "certificates/verify.html", {})


def verify_code(request, code):
    cert, ok = services.verify_certificate(code)
    return render(request, "certificates/verify.html", {"code": code, "cert": cert, "ok": ok, "searched": True}, status=200 if ok else 404)


def about(request):
    return render(request, "activities/about.html")


# ----------------------------------------------------------------- panel según rol
@login_required
def dashboard(request):
    u = request.user
    if u.is_platform_admin:
        return redirect("activities:admin_panel")
    if u.is_ngo:
        return redirect("activities:ngo_panel")
    if u.is_coordinator:
        return redirect("activities:coordinator_panel")
    enrollments = (
        Enrollment.objects.filter(volunteer=u)
        .exclude(status=Enrollment.Status.CANCELLED)
        .select_related("activity__organization", "certificate")
        .order_by("-activity__starts_at")
    )
    total = u.validated_hours()
    required = u.organization.required_hours if u.organization else 500
    return render(request, "panel/volunteer.html", {
        "enrollments": enrollments,
        "total": total,
        "required": required,
        "progress": min(int(total / required * 100), 100) if required else 0,
    })


# ----------------------------------------------------------------- voluntario
@login_required
@require_POST
def enroll(request, pk):
    a = get_object_or_404(Activity, pk=pk)
    try:
        services.enroll(request.user, a)
        messages.success(request, "¡Inscripción confirmada! Te enviamos los detalles por correo.")
    except services.EnrollError as e:
        messages.error(request, str(e))
    return redirect(a)


@login_required
@require_POST
def cancel_enrollment(request, pk):
    e = get_object_or_404(Enrollment, activity_id=pk, volunteer=request.user)
    if e.check_in_at:
        messages.error(request, "No puedes cancelar: ya registraste asistencia.")
    else:
        e.status = Enrollment.Status.CANCELLED
        e.save(update_fields=["status"])
        services.invalidate_public_caches()
        messages.info(request, "Inscripción cancelada.")
    return redirect("activities:dashboard")


@never_cache
def checkin(request):
    """Página que abre el celular al escanear el QR. Pide la ubicación y registra la asistencia."""
    if request.method == "POST":
        if not request.user.is_authenticated:
            return JsonResponse({"ok": False, "message": "Inicia sesión primero."}, status=401)
        try:
            body = json.loads(request.body or "{}")
        except ValueError:
            body = {}
        ticket = body.get("ticket") or request.session.get("checkin_ticket")
        try:
            e, msg = services.register_attendance(request.user, lat=body.get("lat"), lng=body.get("lng"), ticket=ticket)
        except services.CheckinError as err:
            return JsonResponse({"ok": False, "message": str(err)}, status=400)
        request.session.pop("checkin_ticket", None)
        return JsonResponse({"ok": True, "message": msg, "activity": e.activity.title})

    token = request.GET.get("t", "")
    error = None
    if token:
        try:
            request.session["checkin_ticket"] = services.qr_to_ticket(token)
        except services.CheckinError as err:
            error = str(err)
    if not request.user.is_authenticated:
        if error:
            return render(request, "activities/checkin.html", {"error": error})
        # el ticket queda en la sesión y sobrevive al inicio de sesión
        return redirect(f"{reverse('accounts:login')}?next={reverse('activities:checkin')}")
    if not error and not request.session.get("checkin_ticket"):
        error = "Escanea el código QR que muestra la ONG en el lugar de la actividad."
    return render(request, "activities/checkin.html", {"error": error})


@login_required
def certificate_download(request, enrollment_id):
    e = get_object_or_404(Enrollment.objects.select_related("activity__organization", "volunteer"), pk=enrollment_id)
    u = request.user
    allowed = (
        e.volunteer_id == u.pk
        or u.is_platform_admin
        or (u.is_coordinator and e.volunteer.organization_id == u.organization_id)
        or (u.is_ngo and e.activity.organization_id == u.organization_id)
    )
    if not allowed:
        raise PermissionDenied
    try:
        cert = services.get_or_issue_certificate(e)
    except ValueError as err:
        messages.error(request, str(err))
        return redirect("activities:dashboard")
    resp = HttpResponse(services.certificate_pdf(cert), content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="certificado-{cert.code}.pdf"'
    return resp


# ----------------------------------------------------------------- ONG
@ngo_required
def ngo_panel(request):
    org = request.user.organization
    activities = (
        Activity.objects.filter(organization=org)
        .annotate(
            n=Count("enrollments", filter=Q(enrollments__status=Enrollment.Status.ENROLLED)),
            attended=Count("enrollments", filter=Q(enrollments__check_in_at__isnull=False)),
            validated_n=Count("enrollments", filter=Q(enrollments__validated=True)),
        )
        .order_by("-starts_at")
    )
    return render(request, "panel/ngo.html", {"org": org, "activities": activities})


@ngo_required
def activity_create(request, pk=None):
    org = request.user.organization
    instance = _ngo_activity(request, pk) if pk else None
    if not request.user.is_platform_admin and (org is None or not org.verified):
        messages.warning(request, "Tu organización aún no ha sido verificada por el administrador.")
        return redirect("activities:ngo_panel")
    form = ActivityForm(request.POST or None, request.FILES or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        a = form.save(commit=False)
        if not instance:
            a.organization = org
            a.created_by = request.user
        a.save()
        services.invalidate_public_caches()
        messages.success(request, "Actividad guardada y publicada.")
        return redirect("activities:manage", pk=a.pk)
    return render(request, "activities/form.html", {"form": form, "instance": instance})


@ngo_required
@require_GET
def geocode(request):
    return JsonResponse({"results": services.geocode(request.GET.get("q", ""))})


@ngo_required
def activity_manage(request, pk):
    a = _ngo_activity(request, pk)
    result = getattr(a, "result", None)
    result_form = ResultForm(instance=result)

    if request.method == "POST":
        action = request.POST.get("action")
        ids = request.POST.getlist("enrollment")
        qs = a.enrollments.filter(pk__in=ids, status=Enrollment.Status.ENROLLED)
        if action == "validate":
            n = 0
            for e in qs:
                if e.check_in_at:
                    hours = request.POST.get(f"hours_{e.pk}") or None
                    services.validate_enrollment(e, request.user, hours=hours)
                    n += 1
            messages.success(request, f"{n} asistencia(s) validadas.")
        elif action == "reject":
            for e in qs:
                services.validate_enrollment(e, request.user, approve=False)
            messages.info(request, "Validación retirada.")
        elif action == "manual":
            for e in qs:
                services.manual_checkin(e)
            messages.info(request, "Asistencia registrada manualmente (queda marcada como manual).")
        elif action == "result":
            result_form = ResultForm(request.POST, instance=result)
            if result_form.is_valid():
                r = result_form.save(commit=False)
                r.activity = a
                r.recorded_by = request.user
                r.save()
                services.invalidate_public_caches()
                messages.success(request, "Resultados ambientales registrados.")
                return redirect("activities:manage", pk=a.pk)
        elif action == "close":
            a.status = Activity.Status.CLOSED
            a.save(update_fields=["status"])
            services.invalidate_public_caches()
            messages.success(request, "Actividad cerrada.")
        elif action == "reopen":
            a.status = Activity.Status.PUBLISHED
            a.save(update_fields=["status"])
            services.invalidate_public_caches()
        if action != "result" or result_form.is_valid():
            return redirect("activities:manage", pk=a.pk)

    enrollments = a.enrollments.filter(status=Enrollment.Status.ENROLLED).select_related("volunteer__organization").order_by("volunteer__last_name")
    return render(request, "activities/manage.html", {
        "a": a, "enrollments": enrollments, "result_form": result_form, "result": result,
        "stats": {
            "enrolled": enrollments.count(),
            "attended": enrollments.filter(check_in_at__isnull=False).count(),
            "validated": enrollments.filter(validated=True).count(),
        },
    })


@ngo_required
def qr_display(request, pk, mode):
    a = _ngo_activity(request, pk)
    if mode not in ("in", "out"):
        raise PermissionDenied
    return render(request, "activities/qr.html", {"a": a, "mode": mode, "rotate": settings.QR_ROTATE_SECONDS})


@ngo_required
@never_cache
def qr_token(request, pk, mode):
    """Devuelve un QR nuevo cada vez que la pantalla lo pide (cada QR_ROTATE_SECONDS)."""
    a = _ngo_activity(request, pk)
    if mode not in ("in", "out"):
        raise PermissionDenied
    token = services.make_qr_token(a, mode)
    url = f"{settings.SITE_URL}{reverse('activities:checkin')}?t={token}"
    attended = a.enrollments.filter(check_in_at__isnull=False).count()
    left = a.enrollments.filter(check_out_at__isnull=False).count()
    return JsonResponse({"qr": qr_svg_data_uri(url), "expires_in": settings.QR_TOKEN_MAX_AGE, "checked_in": attended, "checked_out": left, "token": token})


# ----------------------------------------------------------------- coordinador
@coordinator_required
def coordinator_panel(request):
    u = request.user
    if u.organization is None:
        raise PermissionDenied
    students = services.coordinator_students(u)
    q = request.GET.get("q", "").strip()
    if q:
        students = students.filter(Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(student_id__icontains=q))
    if request.GET.get("formato") == "csv":
        resp = HttpResponse(content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = 'attachment; filename="horas-sociales.csv"'
        resp.write("﻿")
        w = csv.writer(resp)
        w.writerow(["Carnet", "Apellidos", "Nombres", "Correo", "Actividades validadas", "Horas validadas"])
        for s in students:
            w.writerow([s.student_id, s.last_name, s.first_name, s.email, s.activities_n, s.hours or 0])
        return resp
    total = students.aggregate(t=Sum("hours"))
    return render(request, "panel/coordinator.html", {"students": students, "org": u.organization, "q": q})


@coordinator_required
def coordinator_student(request, user_id):
    s = get_object_or_404(User, pk=user_id, role=User.Role.VOLUNTEER)
    if not request.user.is_platform_admin and s.organization_id != request.user.organization_id:
        raise PermissionDenied  # cada coordinador solo ve a sus estudiantes
    enrollments = s.enrollments.filter(validated=True).select_related("activity__organization", "certificate").order_by("-activity__starts_at")
    return render(request, "panel/student.html", {"s": s, "enrollments": enrollments, "total": s.validated_hours()})


# ----------------------------------------------------------------- administrador
@admin_required
def admin_panel(request):
    if request.method == "POST" and request.POST.get("action") == "hide":
        Activity.objects.filter(pk=request.POST.get("activity")).update(status=Activity.Status.HIDDEN)
        services.invalidate_public_caches()
        messages.info(request, "Actividad ocultada.")
        return redirect("activities:admin_panel")
    if request.method == "POST":
        org = get_object_or_404(Organization, pk=request.POST.get("org"))
        if request.POST.get("action") == "verify":
            org.verified = True
            org.verified_at = timezone.now()
            org.save(update_fields=["verified", "verified_at"])
            messages.success(request, f"{org.name} verificada.")
        elif request.POST.get("action") == "unverify":
            org.verified = False
            org.save(update_fields=["verified"])
            messages.info(request, f"{org.name} quedó sin verificar.")
        return redirect("activities:admin_panel")
    return render(request, "panel/admin.html", {
        "pending": Organization.objects.filter(verified=False).order_by("-created_at"),
        "orgs": Organization.objects.filter(verified=True).annotate(n=Count("members")),
        "activities": Activity.objects.select_related("organization").order_by("-created_at")[:15],
        "impact": services.get_impact(request),
        "counts": {
            "users": User.objects.count(),
            "volunteers": User.objects.filter(role=User.Role.VOLUNTEER).count(),
            "certificates": Certificate.objects.count(),
        },
    })


def error_403(request, exception=None):
    return render(request, "403.html", status=403)


def error_404(request, exception=None):
    return render(request, "404.html", status=404)
