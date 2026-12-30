"""WSGI entry point. Runs in production mode unless DJANGO_ENV says otherwise."""
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "hrms.settings")

application = get_wsgi_application()
