from .settings import *  # noqa: F401, F403

DEBUG = True
ALLOWED_HOSTS = ["*"]
CSRF_TRUSTED_ORIGINS = [
    "http://localhost:8000",
    "http://localhost:8072",
    "http://*.localhost:8072",
    "http://127.0.0.1:8000",
    "http://127.0.0.1:8072",
]
