"""Carga las instituciones de educación superior autorizadas en El Salvador.

Fuente: MINEDUCYT, "Instituciones de educación superior legalmente establecidas en El Salvador
y autorizadas para funcionar" (abril de 2021): https://enlaces.mined.gob.sv/descarga/instituciones2021.pdf

Así el estudiante elige su institución al registrarse. Se crean ya verificadas (vienen del listado
oficial) y sin coordinador: la cuenta de coordinador la crea o aprueba el administrador, para que nadie
pueda ver horas de estudiantes haciéndose pasar por una universidad.
"""
from django.db import migrations
from django.utils import timezone

# (nombre oficial, siglas, horas sociales por defecto)
INSTITUCIONES = [
    # Estatales: universidad
    ("Universidad de El Salvador", "UES", 500),
    # Estatales: institutos especializados
    ("Escuela Especializada en Ingeniería ITCA-FEPADE", "ITCA-FEPADE", 500),
    ("Escuela Superior Franciscana Especializada ESFE-AGAPE", "ESFE-AGAPE", 500),
    ("Instituto Especializado de Educación Superior para la Formación Diplomática", "IEESFORD", 500),
    ("Academia Nacional de Seguridad Pública", "ANSP", 500),
    ("Escuela Militar “Capitán General Gerardo Barrios”", "", 500),
    ("Escuela Nacional de Agricultura “Roberto Quiñónez”", "ENA", 500),
    # Estatales: institutos tecnológicos
    ("Instituto Tecnológico de Chalatenango", "ITCHA", 300),
    ("Instituto Tecnológico de Usulután", "ITU", 300),
    # Privadas: universidades
    ("Universidad Albert Einstein", "UAE", 500),
    ("Universidad Autónoma de Santa Ana", "UNASA", 500),
    ("Universidad Gerardo Barrios", "UGB", 500),
    ("Universidad Católica de El Salvador", "UNICAES", 500),
    ("Universidad Centroamericana José Simeón Cañas", "UCA", 500),
    ("Universidad Cristiana de las Asambleas de Dios", "UCAD", 500),
    ("Universidad de Oriente", "UNIVO", 500),
    ("Universidad de Sonsonate", "USO", 500),
    ("Universidad Don Bosco", "UDB", 500),
    ("Universidad Dr. Andrés Bello", "UNAB", 500),
    ("Universidad Dr. José Matías Delgado", "UJMD", 500),
    ("Universidad Evangélica de El Salvador", "UEES", 500),
    ("Universidad Francisco Gavidia", "UFG", 500),
    ("Universidad Luterana Salvadoreña", "ULS", 500),
    ("Universidad Modular Abierta", "UMA", 500),
    ("Universidad Monseñor Oscar Arnulfo Romero", "UMOAR", 500),
    ("Universidad Nueva San Salvador", "UNSSA", 500),
    ("Universidad Panamericana", "UPAN", 500),
    ("Universidad Pedagógica de El Salvador “Dr. Luis Alonso Aparicio”", "UPED", 500),
    ("Universidad Politécnica de El Salvador", "UPES", 500),
    ("Universidad Salvadoreña Alberto Masferrer", "USAM", 500),
    ("Universidad Técnica Latinoamericana", "UTLA", 500),
    ("Universidad Tecnológica de El Salvador", "UTEC", 500),
    # Privadas: institutos especializados
    ("Instituto Especializado de Educación Superior “El Espíritu Santo”", "", 500),
    ("Escuela de Comunicación Mónica Herrera", "", 500),
    ("Escuela Superior de Economía y Negocios", "ESEN", 500),
    ("Instituto Superior de Economía y Administración de Empresas", "ISEADE", 500),
    ("Centro Cultural Salvadoreño Americano (instituto especializado)", "", 500),
    ("Instituto Especializado de Profesionales de la Salud", "IEPROES", 500),
    # Privadas: institutos tecnológicos
    ("Instituto Americano de Educación Superior", "", 300),
    ("Instituto Tecnológico “Escuela Técnica para la Salud”", "", 300),
    ("Instituto Tecnológico “Padre Segundo Montes”", "", 300),
]


def cargar(apps, schema_editor):
    Organization = apps.get_model("accounts", "Organization")
    ahora = timezone.now()
    for nombre, siglas, horas in INSTITUCIONES:
        org, creada = Organization.objects.get_or_create(
            name=nombre,
            defaults=dict(kind="UNIVERSITY", short_name=siglas, required_hours=horas,
                          verified=True, verified_at=ahora),
        )
        if not creada and not org.verified and org.kind == "UNIVERSITY":
            org.verified, org.verified_at = True, ahora
            org.save(update_fields=["verified", "verified_at"])


def quitar(apps, schema_editor):
    Organization = apps.get_model("accounts", "Organization")
    # Solo se borran las que no tienen miembros (no se pierden estudiantes)
    Organization.objects.filter(name__in=[n for n, _, _ in INSTITUCIONES], members__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [("accounts", "0001_initial")]
    operations = [migrations.RunPython(cargar, quitar)]
