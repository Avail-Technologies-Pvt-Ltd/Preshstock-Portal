import os
from .settings import *  # noqa: F401, F403

DEBUG = False
SECRET_KEY = "test-only-freshstock-secret-key"
ALLOWED_HOSTS = ["*"]

DATABASES = {
    "default": {
        "ENGINE": "django_tenants.postgresql_backend",
        "NAME": os.environ.get("TEST_DB_NAME", os.environ.get("DB_NAME", "freshstock_portal_dev")),
        "USER": os.environ.get("TEST_DB_USER", os.environ.get("DB_USER", "freshstock_user")),
        "PASSWORD": os.environ.get("TEST_DB_PASSWORD", os.environ.get("DB_PASSWORD", "freshstock_dev_pass")),
        "HOST": os.environ.get("TEST_DB_HOST", os.environ.get("DB_HOST", "localhost")),
        "PORT": os.environ.get("TEST_DB_PORT", os.environ.get("DB_PORT", "5432")),
    }
}

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
