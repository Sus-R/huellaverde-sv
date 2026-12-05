"""Configuración de Huella Verde SV.

Todo lo que cambia entre local y AWS llega por variables de entorno, así
las instancias EC2 no guardan estado ni secretos en el código (12-factor).
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def env(name, default=None):
    return os.environ.get(name, default)


def env_bool(name, default=False):
    return env(name, str(default)).lower() in ("1", "true", "yes", "si")


SECRET_KEY = env("DJANGO_SECRET_KEY", "dev-insecure-key-cambiar-en-produccion")
DEBUG = env_bool("DJANGO_DEBUG", True)
SITE_URL = env("SITE_URL", "http://localhost:8000").rstrip("/")

ALLOWED_HOSTS = [h.strip() for h in env("ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in env("CSRF_TRUSTED_ORIGINS", SITE_URL).split(",") if o.strip()]

# Datos de la instancia (los escribe el user-data de EC2) para demostrar el balanceo
INSTANCE_ID = env("INSTANCE_ID", "local")
INSTANCE_AZ = env("INSTANCE_AZ", "local")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "rest_framework",
    "rest_framework.authtoken",
    "drf_spectacular",
    "accounts",
    "activities",
    "api",
]

MIDDLEWARE = [
    "config.middleware.HealthCheckMiddleware",  # antes de validar el Host: el ALB llama por IP
    "config.middleware.ServerTimingMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "accounts.middleware.EnforceMFAMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "config.context_processors.site",
            ],
        },
    },
]

# ---------- Base de datos: PostgreSQL en RDS, SQLite en local ----------
if env("DB_HOST"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "HOST": env("DB_HOST"),
            "PORT": env("DB_PORT", "5432"),
            "NAME": env("DB_NAME", "huellaverde"),
            "USER": env("DB_USER", "huellaverde"),
            "PASSWORD": env("DB_PASSWORD", ""),
            "CONN_MAX_AGE": 60,
            "CONN_HEALTH_CHECKS": True,
            "OPTIONS": {"sslmode": env("DB_SSLMODE", "require"), "connect_timeout": 3},
        }
    }
else:
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}}

# ---------- Caché y sesiones: Redis en ElastiCache, memoria en local ----------
if env("REDIS_URL"):
    CACHES = {
        "default": {
            "BACKEND": "django_redis.cache.RedisCache",
            "LOCATION": env("REDIS_URL"),
            "OPTIONS": {
                "CLIENT_CLASS": "django_redis.client.DefaultClient",
                "IGNORE_EXCEPTIONS": True,
                # sin tiempo límite, una petición quedaría colgada si Redis no responde
                "SOCKET_CONNECT_TIMEOUT": 1,
                "SOCKET_TIMEOUT": 1,
            },
            "KEY_PREFIX": "hv",
            "TIMEOUT": 300,
        }
    }
    DJANGO_REDIS_IGNORE_EXCEPTIONS = True  # si Redis cae, la app sigue funcionando sin caché
    SESSION_ENGINE = "django.contrib.sessions.backends.cached_db"
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "TIMEOUT": 300}}

AUTH_USER_MODEL = "accounts.User"
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "activities:dashboard"
LOGOUT_REDIRECT_URL = "activities:home"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "es"
TIME_ZONE = "America/El_Salvador"
USE_I18N = True
USE_TZ = True

# ---------- Archivos: estáticos con WhiteNoise + CDN de Cloudflare, media en S3 privado ----------
# CDN: en AWS los estáticos se piden a un Cloudflare Worker (huellaverde-cdn) que los toma de
# este mismo sitio y los guarda en caché en el borde. WhiteNoise sigue sirviendo /static/ como origen.
STATIC_HOST = env("STATIC_HOST", "").rstrip("/")
STATIC_URL = STATIC_HOST + "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
if env("AWS_STORAGE_BUCKET_NAME"):
    # Fotos y certificados en S3 privado; se entregan con URLs firmadas que vencen
    STORAGES["default"] = {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "bucket_name": env("AWS_STORAGE_BUCKET_NAME"),
            "region_name": env("AWS_REGION", "us-east-1"),
            "location": "media",
            "custom_domain": env("MEDIA_DOMAIN") or None,
            "querystring_auth": not bool(env("MEDIA_DOMAIN")),
            "file_overwrite": False,
            "object_parameters": {"CacheControl": "public, max-age=86400"},
        },
    }
if DEBUG:
    STORAGES["staticfiles"] = {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}
WHITENOISE_MAX_AGE = 60 * 60 * 24 * 365  # 1 año: los nombres llevan hash, cada versión es inmutable

# ---------- Correo: SES en AWS, consola en local ----------
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "Huella Verde SV <no-reply@huellaverde.local>")
if env("EMAIL_BACKEND") == "ses":
    EMAIL_BACKEND = "activities.email_ses.SESEmailBackend"
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

# ---------- Seguridad detrás del ALB (HTTPS termina en el balanceador) ----------
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = False
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
    # La redirección HTTP->HTTPS la hace el ALB (listener 80 -> 443)
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_AGE = 60 * 60 * 8
X_FRAME_OPTIONS = "DENY"

# ---------- API ----------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        # Solo token: así la API no se puede usar con una sesión web que no pasó por MFA
        "rest_framework.authentication.TokenAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.AnonRateThrottle", "rest_framework.throttling.UserRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {"anon": "120/min", "user": "600/min"},
}
SPECTACULAR_SETTINGS = {
    "TITLE": "Huella Verde SV API",
    "DESCRIPTION": "API REST para universidades y ONG: actividades, asistencia, horas sociales, certificados e impacto ambiental.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
}

# ---------- Reglas de negocio ----------
QR_TOKEN_MAX_AGE = int(env("QR_TOKEN_MAX_AGE", "30"))     # segundos de validez de cada QR
QR_ROTATE_SECONDS = int(env("QR_ROTATE_SECONDS", "15"))   # cada cuánto cambia el QR en pantalla
CHECKIN_MAX_DISTANCE_M = int(env("CHECKIN_MAX_DISTANCE_M", "500"))
NOMINATIM_USER_AGENT = env("NOMINATIM_USER_AGENT", "HuellaVerdeSV/1.0 (proyecto academico)")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
