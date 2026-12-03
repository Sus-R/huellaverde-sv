"""Certificado PDF con ReportLab: horas, actividad, código único y QR a la página pública de verificación."""
import io

import qrcode
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

GREEN = colors.HexColor("#1f6f4a")
GREEN_LIGHT = colors.HexColor("#e7f3ec")
INK = colors.HexColor("#1d2b24")
MUTED = colors.HexColor("#5b6b63")

MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def _fecha(dt):
    dt = timezone.localtime(dt)
    return f"{dt.day} de {MONTHS[dt.month - 1]} de {dt.year}"


def _qr_image(text):
    img = qrcode.make(text, box_size=8, border=1)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return ImageReader(buf)


def render_certificate(cert):
    e = cert.enrollment
    a = e.activity
    v = e.volunteer
    buf = io.BytesIO()
    w, h = landscape(letter)
    c = canvas.Canvas(buf, pagesize=(w, h))
    c.setTitle(f"Certificado {cert.code}")
    c.setAuthor("Huella Verde SV")

    # Marco
    c.setFillColor(GREEN_LIGHT)
    c.rect(0, 0, w, h, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.roundRect(28, 28, w - 56, h - 56, 14, stroke=0, fill=1)
    c.setStrokeColor(GREEN)
    c.setLineWidth(2)
    c.roundRect(40, 40, w - 80, h - 80, 10, stroke=1, fill=0)

    # Encabezado
    c.setFillColor(GREEN)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(64, h - 82, "HUELLA VERDE SV")
    c.setFillColor(MUTED)
    c.setFont("Helvetica", 9)
    c.drawString(64, h - 96, "Voluntariado ambiental con horas sociales verificables")
    c.drawRightString(w - 64, h - 82, f"Código: {cert.code}")
    c.drawRightString(w - 64, h - 96, f"Emitido el {_fecha(cert.issued_at)}")

    c.setFillColor(INK)
    c.setFont("Helvetica-Bold", 30)
    c.drawCentredString(w / 2, h - 165, "Certificado de horas sociales")
    c.setFont("Helvetica", 13)
    c.setFillColor(MUTED)
    c.drawCentredString(w / 2, h - 200, "Se certifica que")

    c.setFillColor(GREEN)
    c.setFont("Helvetica-Bold", 26)
    c.drawCentredString(w / 2, h - 240, v.get_full_name() or v.username)

    c.setFillColor(INK)
    c.setFont("Helvetica", 12)
    uni = str(v.organization) if v.organization else ""
    carnet = f"Carnet {v.student_id}" if v.student_id else ""
    line = " · ".join(x for x in [carnet, uni] if x)
    if line:
        c.drawCentredString(w / 2, h - 262, line)

    c.setFont("Helvetica", 13)
    c.drawCentredString(w / 2, h - 300, f"completó {cert.hours} horas de voluntariado ambiental en la actividad")
    c.setFont("Helvetica-Bold", 15)
    c.drawCentredString(w / 2, h - 324, f"«{a.title}»")
    c.setFont("Helvetica", 12)
    c.setFillColor(MUTED)
    c.drawCentredString(w / 2, h - 346, f"{a.get_kind_display()} · {a.place_name} · {_fecha(a.starts_at)}")
    c.drawCentredString(w / 2, h - 364, f"Organizada y validada por {a.organization.name}")

    result = getattr(a, "result", None)
    if result:
        parts = []
        if result.waste_kg:
            parts.append(f"{result.waste_kg} kg de residuos recolectados")
        if result.trees_planted:
            parts.append(f"{result.trees_planted} árboles plantados")
        if parts:
            c.setFillColor(GREEN)
            c.setFont("Helvetica-Oblique", 11)
            c.drawCentredString(w / 2, h - 386, "Impacto de la jornada: " + " y ".join(parts))

    # Pie: QR + texto de verificación
    url = cert.get_verify_url()
    c.drawImage(_qr_image(url), 64, 60, width=88, height=88)
    c.setFillColor(INK)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(164, 128, "Verifica este certificado")
    c.setFont("Helvetica", 9)
    c.setFillColor(MUTED)
    c.drawString(164, 113, "Escanea el código QR o visita:")
    c.drawString(164, 99, url)
    c.drawString(164, 78, "Asistencia registrada con QR rotativo y geolocalización; horas validadas por la ONG.")

    c.setStrokeColor(MUTED)
    c.setLineWidth(0.7)
    c.line(w - 290, 100, w - 64, 100)
    c.setFillColor(INK)
    c.setFont("Helvetica", 10)
    validator = e.validated_by.get_full_name() if e.validated_by else a.organization.name
    c.drawCentredString(w - 177, 86, validator)
    c.setFillColor(MUTED)
    c.setFont("Helvetica", 9)
    c.drawCentredString(w - 177, 73, f"Validó · {a.organization.name}")

    c.showPage()
    c.save()
    return buf.getvalue()
