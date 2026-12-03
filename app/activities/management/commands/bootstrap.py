"""Arranque de cada instancia: migraciones y datos iniciales protegidos con un candado.

Cuando el Auto Scaling Group lanza 2 instancias a la vez, las dos ejecutan este
comando; el candado de PostgreSQL (pg_advisory_lock) hace que solo una migre y
la otra espere, sin chocar.
"""
import os

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import connection

LOCK_ID = 74210001


class Command(BaseCommand):
    help = "Migra la base de datos y carga datos de demostración si está vacía"

    def add_arguments(self, parser):
        parser.add_argument("--no-seed", action="store_true")

    def handle(self, *args, **opts):
        pg = connection.vendor == "postgresql"
        if pg:
            with connection.cursor() as cur:
                cur.execute("SELECT pg_advisory_lock(%s)", [LOCK_ID])
        try:
            call_command("migrate", interactive=False, verbosity=1)
            if not opts["no_seed"] and os.environ.get("SEED_DEMO", "true").lower() in ("1", "true", "yes"):
                call_command("seed_demo")
        finally:
            if pg:
                with connection.cursor() as cur:
                    cur.execute("SELECT pg_advisory_unlock(%s)", [LOCK_ID])
