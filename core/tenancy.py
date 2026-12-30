"""Shared-database multi-tenancy.

Every tenant-owned row carries an ``organization`` foreign key. A thread-local
holds the "current" organization for the active request; model managers filter
to it automatically, and a ``pre_save`` signal stamps it onto new rows. When no
organization is set (migrations, management commands, a superuser with no
membership) querysets are unscoped, so administrative and offline code still
sees everything.
"""
import threading

from django.db import models
from django.db.models.signals import pre_save

_state = threading.local()


def set_current_organization(org):
    _state.org = org


def get_current_organization():
    return getattr(_state, "org", None)


def clear_current_organization():
    _state.org = None


class use_organization:
    """Context manager: run a block scoped to one organization (handy in tests,
    management commands and background jobs)."""

    def __init__(self, org):
        self.org = org

    def __enter__(self):
        self._previous = get_current_organization()
        set_current_organization(self.org)
        return self.org

    def __exit__(self, *exc):
        set_current_organization(self._previous)
        return False


class TenantQuerySet(models.QuerySet):
    def for_organization(self, org):
        return self.filter(organization=org)


class TenantManager(models.Manager.from_queryset(TenantQuerySet)):
    """Default manager that scopes to the current organization when one is set."""

    def get_queryset(self):
        qs = super().get_queryset()
        org = get_current_organization()
        return qs.filter(organization=org) if org is not None else qs


class UnscopedManager(models.Manager.from_queryset(TenantQuerySet)):
    """Escape hatch: never filters by tenant. Used as the base manager so
    Django's internal operations (cascades, validation, serialization) are not
    silently narrowed."""


class TenantOwned(models.Model):
    """Abstract base for every tenant-owned model."""

    organization = models.ForeignKey("core.Organization", on_delete=models.CASCADE,
                                     editable=False, related_name="+")

    objects = TenantManager()
    all_objects = UnscopedManager()

    class Meta:
        abstract = True
        base_manager_name = "all_objects"


def _organization_from_parent(instance):
    """A child row (leave, payroll, interview, …) inherits the tenant of the
    parent it points at, so it can never be filed under the wrong tenant."""
    for field in instance._meta.concrete_fields:
        if field.is_relation and field.many_to_one and field.name != "organization":
            try:
                related = getattr(instance, field.name)
            except Exception:  # noqa: BLE001  (unset/broken relation — just skip it)
                related = None
            if getattr(related, "organization_id", None):
                return related.organization
    return None


def _stamp_organization(sender, instance, **kwargs):
    """Fill ``organization`` on first save, whatever the model's own save() does:
    from the current request tenant, else inherited from the row's parent."""
    if getattr(instance, "organization_id", "missing") is None:
        org = get_current_organization() or _organization_from_parent(instance)
        if org is not None:
            instance.organization = org


pre_save.connect(_stamp_organization, dispatch_uid="tenant_stamp_organization")
