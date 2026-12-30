#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""
import os
import sys


def main():
    from hrms.env import use_development_defaults
    use_development_defaults()
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "hrms.settings")
    from django.core.management import execute_from_command_line
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
