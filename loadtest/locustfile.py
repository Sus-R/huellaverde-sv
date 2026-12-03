"""Prueba de carga: simula el pico de un sábado de limpiezas (muchos estudiantes consultando a la vez).

Uso (desde la carpeta loadtest):
    pip install locust
    locust -f locustfile.py --host https://huellaverde.ges-sv.xyz

El WAF bloquea a una IP que pase de 1,000 peticiones en 5 minutos. Para la
demostración de autoescalado, copiar la salida LoadTestKey del stack:
    set LOADTEST_KEY=<valor>        (Windows)   |   export LOADTEST_KEY=<valor>   (Linux/Mac)
Con ese encabezado el WAF deja pasar la prueba de carga.
"""
import os

from locust import HttpUser, between, task

KEY = os.environ.get("LOADTEST_KEY")


class Voluntario(HttpUser):
    wait_time = between(0.5, 2)

    def on_start(self):
        if KEY:
            self.client.headers["X-Load-Test"] = KEY
        self.client.headers["User-Agent"] = "Locust-HuellaVerde"

    @task(4)
    def actividades_sin_cache(self):
        # ?nocache=1 obliga a consultar la base de datos: genera CPU para el autoescalado
        self.client.get("/actividades/?nocache=1", name="/actividades/ (sin caché)")

    @task(3)
    def actividades_con_cache(self):
        self.client.get("/actividades/", name="/actividades/ (con caché)")

    @task(2)
    def impacto(self):
        self.client.get("/api/v1/impact/?nocache=1", name="/api/v1/impact (sin caché)")

    @task(2)
    def impacto_cache(self):
        self.client.get("/api/v1/impact/", name="/api/v1/impact (con caché)")

    @task(1)
    def inicio(self):
        self.client.get("/")
