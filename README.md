# Huella Verde SV 🌱

Plataforma web que conecta a **ONG ambientales** con **estudiantes que necesitan horas sociales** en El Salvador.
La asistencia se registra con un **QR rotativo + geolocalización**, la ONG valida las horas, el estudiante descarga un
**certificado PDF verificable** y la plataforma mide el **impacto ambiental** (kg de residuos, árboles plantados).

- **Sitio:** https://huellaverde.ges-sv.xyz
- **API (Swagger):** https://huellaverde.ges-sv.xyz/api/v1/docs/
- **ODS:** 13, 14 y 15 (apoyo: 4.7 y 17)

## Arquitectura en AWS (IaaS)

```
Usuario ──HTTPS──► Route 53 ──► AWS WAF ──► ALB (2 zonas, certificado ACM)
   │                                           │
   │ /static/ (css, js, img)                   ▼
   └──────► Cloudflare Worker (CDN) ─────► Auto Scaling Group (EC2 t3.micro, 2–4) ──► S3 privado (URLs firmadas)
                                            Nginx + Gunicorn + Django
                                                   │                    │
                                      RDS PostgreSQL Multi-AZ   ElastiCache Redis
```

> AWS Academy Learner Lab no permite crear distribuciones de CloudFront (`cloudfront:CreateDistribution` denegado),
> por eso el WAF va en el balanceador (WAF regional) y la CDN de estáticos es un Cloudflare Worker
> (`cloudflare/huellaverde-cdn.js`), igual que en la práctica de CDN del curso.

| Requisito | Implementación |
|---|---|
| IaaS + dominio | EC2 en VPC propia, dominio `huellaverde.ges-sv.xyz` delegado de GoDaddy a Route 53 |
| Control de versiones | Git + GitHub, CI con GitHub Actions (pruebas + validación de plantillas) |
| API | API REST propia (DRF + OpenAPI/Swagger) y consumo de OpenStreetMap (Nominatim, mapas) y Open‑Meteo |
| Balanceo de carga | Application Load Balancer con health checks a `/api/v1/health/` |
| Arquitectura redundante | 2 zonas de disponibilidad, instancias sin estado, RDS Multi‑AZ |
| Autoescalado | Auto Scaling Group 2–4 instancias, política de seguimiento de CPU al 50 % |
| Respaldo y DR | Backups automáticos de RDS (7 días, restauración a un punto en el tiempo), snapshot final, S3 versionado, infraestructura como código (CloudFormation) |
| HTTPS | Certificado ACM en el ALB, redirección 80→443, TLS 1.2+, HSTS |
| WAF | AWS WAF regional asociado al ALB, con reglas administradas (SQLi, XSS/Common, entradas maliciosas, reputación IP) y límite por IP |
| MFA | TOTP obligatorio para ONG, coordinadores y administradores |
| Caché | Redis (listado de actividades, panel de impacto, sesiones, geocodificación, clima) |
| CDN | Cloudflare Worker `huellaverde-cdn` cachea `/static/` en el borde (encabezado `X-CDN-Cache`); Leaflet y Chart.js por CDN pública |

## Estructura

```
app/            Proyecto Django (accounts, activities, api)
infra/          Plantillas de CloudFormation (01-dns, 02-huellaverde)
deploy/         Script de arranque de EC2, Nginx y Gunicorn
loadtest/       Prueba de carga con Locust
docs/           Documentación y plan de recuperación
```

## Correr en local

```bash
cd app
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
DEMO_PASSWORD=Demo-Local-2026 python manage.py seed_demo
python manage.py runserver
python manage.py test        # pruebas de punta a punta
```

## Despliegue

1. Crear el stack `infra/01-dns.yaml` y copiar sus 4 servidores de nombres como registros **NS** `huellaverde` en GoDaddy.
2. Crear el stack `infra/02-huellaverde.yaml` con `GitRepoUrl` apuntando a este repositorio.
3. Para publicar una nueva versión: `git push` a `main` y en EC2 → Auto Scaling Groups → *Instance refresh*.
