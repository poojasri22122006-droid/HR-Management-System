"""Interactive first-time local setup after migrations."""
import os

from hrms.env import use_development_defaults

use_development_defaults()
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "hrms.settings")

import django

django.setup()

from django.contrib.auth import get_user_model
from django.core.management import call_command

from core.models import Employee

if not get_user_model().objects.filter(is_superuser=True, is_active=True).exists():
    print("\nCreate your administrator login. Remember the username and password.")
    call_command("createsuperuser")
else:
    print("\nAn administrator account already exists. Use your existing login details.")

if not Employee.objects.exists():
    try:
        answer = input("Add fictional demo records? [Y/n]: ").strip().lower()
    except EOFError:
        answer = "n"
    if answer in ("", "y", "yes"):
        call_command("seed_demo")
print("\nSetup complete. Sign in at http://127.0.0.1:8000/")
