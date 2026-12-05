import os
from decouple import config
from .settings import *  # noqa: F401, F403

PLATFORM_PORT = config("PLATFORM_PORT", default="")
PLATFORM_DOMAIN = config("PLATFORM_DOMAIN", default="freshstock.co.zw")
TENANT_BASE_DOMAIN = config("TENANT_BASE_DOMAIN", default="freshstock.co.zw")

DEBUG = config("DEBUG", default=False, cast=bool)
ALLOWED_HOSTS = [
    h.strip()
    for h in os.environ.get(
        "ALLOWED_HOSTS",
        config("ALLOWED_HOSTS", default="freshstock.co.zw,.freshstock.co.zw,localhost,127.0.0.1"),
    ).split(",")
    if h.strip()
]

csrf_raw = os.environ.get(
    "CSRF_TRUSTED_ORIGINS",
    config(
        "CSRF_TRUSTED_ORIGINS",
        default="https://freshstock.co.zw,https://*.freshstock.co.zw,http://freshstock.co.zw,http://*.freshstock.co.zw,http://*.nip.io,https://*.nip.io",
    ),
)
if csrf_raw:
    CSRF_TRUSTED_ORIGINS = [o.strip() for o in csrf_raw.split(",") if o.strip()]

CSRF_COOKIE_SECURE = config("CSRF_COOKIE_SECURE", default=False, cast=bool)
SESSION_COOKIE_SECURE = config("SESSION_COOKIE_SECURE", default=False, cast=bool)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
