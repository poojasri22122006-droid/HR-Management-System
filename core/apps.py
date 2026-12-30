from django.apps import AppConfig
from django.db.models.signals import post_migrate


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core"

    def ready(self):
        from . import audit
        from .roles import sync_roles
        audit.connect()
        post_migrate.connect(sync_roles, sender=self, dispatch_uid="core.sync_roles")
