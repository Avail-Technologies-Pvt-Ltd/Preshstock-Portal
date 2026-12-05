import os
from pathlib import Path
from decouple import config

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = config("SECRET_KEY", default="dev-insecure-freshstock-secret-key-change-in-prod")
DEBUG = config("DEBUG", default=False, cast=bool)

allowed_hosts_raw = config(
    "ALLOWED_HOSTS",
    default="localhost,127.0.0.1,host.docker.internal,web",
).split(",")
ALLOWED_HOSTS = [h.strip() for h in allowed_hosts_raw if h.strip()] + [
    ".localhost",
    ".local",
    "freshstock.co.zw",
    ".freshstock.co.zw",
]

# ── django-tenants configuration ──────────────────────────────────────────────
TENANT_MODEL = "tenants.Company"
TENANT_DOMAIN_MODEL = "tenants.Domain"
DATABASE_ROUTERS = ["django_tenants.routers.TenantSyncRouter"]
PUBLIC_SCHEMA_URLCONF = "freshstock_hub.urls_public"
ROOT_URLCONF = "freshstock_hub.urls"

SHARED_APPS = [
    "django_tenants",
    "tenants",
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.admin",
]

TENANT_APPS = [
    "rest_framework",
    "django_filters",
    "companies",
    "catalog",
    "sync_gateway",
    "dashboard",
]

INSTALLED_APPS = list(SHARED_APPS) + [app for app in TENANT_APPS if app not in SHARED_APPS]

MIDDLEWARE = [
    "freshstock_hub.middleware.FreshStockTenantMiddleware",
    "freshstock_hub.middleware.HostNormalizationMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "freshstock_hub.wsgi.application"

# PostgreSQL everywhere with django_tenants backend
DATABASES = {
    "default": {
        "ENGINE": "django_tenants.postgresql_backend",
        "NAME": os.environ.get("DB_NAME", config("DB_NAME", default="freshstock_portal_dev")),
        "USER": os.environ.get("DB_USER", config("DB_USER", default="freshstock_user")),
        "PASSWORD": os.environ.get("DB_PASSWORD", config("DB_PASSWORD", default="freshstock_dev_pass")),
        "HOST": os.environ.get("DB_HOST", config("DB_HOST", default="db")),
        "PORT": os.environ.get("DB_PORT", config("DB_PORT", default="5432")),
        "CONN_MAX_AGE": 60,
    }
}

LOGIN_URL = "/login/"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/login/"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 6}},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
}

SESSION_COOKIE_DOMAIN = None
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 86400 * 7

PLATFORM_PORT = config("PLATFORM_PORT", default="8072")
PLATFORM_DOMAIN = config("PLATFORM_DOMAIN", default="localhost")
TENANT_BASE_DOMAIN = config("TENANT_BASE_DOMAIN", default="localhost")
