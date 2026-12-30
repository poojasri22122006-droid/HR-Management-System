"""Settings for `manage.py test`: quiet, and with a fast password hasher."""
import os

os.environ.setdefault("LOG_LEVEL", "CRITICAL")
os.environ.setdefault("MFA_REQUIRED", "0")

from .settings import *  # noqa: E402, F403

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
LOGGING["loggers"]["django"]["level"] = "CRITICAL"  # noqa: F405
