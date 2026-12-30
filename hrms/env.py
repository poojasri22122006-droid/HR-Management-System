"""Small helpers for reading typed configuration from environment variables."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent


def load():
    load_dotenv(BASE_DIR / ".env")


def use_development_defaults():
    """For local tools (manage.py). Values from the shell or .env always win.

    wsgi.py and asgi.py do not call this, so a served application is in
    production mode unless DJANGO_ENV says otherwise.
    """
    load()
    os.environ.setdefault("DJANGO_ENV", "development")


def text(name, default=""):
    return os.getenv(name, default).strip()


def flag(name, default=False):
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def number(name, default):
    value = os.getenv(name, "").strip()
    return int(value) if value else default


def items(name, default=""):
    return [part.strip() for part in os.getenv(name, default).split(",") if part.strip()]
