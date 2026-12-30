"""Audit trail. Signals capture every ORM write, whichever screen made it.

Each entry goes to the AuditLog table and to the "audit" logger, so a copy
can be shipped somewhere the application cannot alter.
"""
import logging

from django.contrib.auth import get_user_model
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.db.models.signals import m2m_changed, post_delete, post_save, pre_delete, pre_save

from . import context

logger = logging.getLogger("audit")
HIDDEN_FIELDS = {"password"}
IGNORED_FIELDS = {"id", "last_login", "submitted_at"}


def record(action, obj=None, changes=None, actor=None, name=""):
    from .models import AuditLog
    actor = actor or context.current_user()
    entry = AuditLog.objects.create(
        actor_id=actor.pk if actor else None, actor_name=actor.get_username() if actor else "",
        ip_address=context.client_ip(), request_id=context.request_id(), action=action,
        object_type=obj._meta.model_name if obj is not None else "",
        object_id=str(obj.pk) if obj is not None else "",
        object_name=(str(obj) if obj is not None else name)[:200], changes=changes or {})
    if action in ("access_granted", "access_removed", "exported", "mfa_removed") or (
            action == "deleted" and obj is not None and obj._meta.model_name in ("employee", "payroll", "auditlog")):
        _alert(entry)
    logger.info("%s %s", action, entry.object_type or "-", extra={"audit": {
        "id": entry.pk, "actor_id": entry.actor_id, "ip": entry.ip_address, "action": action,
        "object_type": entry.object_type, "object_id": entry.object_id, "fields": sorted(entry.changes)}})
    return entry


def _alert(entry):
    """Notify HR admins of a security-sensitive event. Best-effort; never blocks the write."""
    try:
        from .services_hr import notify_hr
        notify_hr(f"Security event: {entry.action.replace('_',' ')} on {entry.object_name or entry.object_type}",
                  level="warning")
    except Exception:  # pragma: no cover - alerting must not break the audited action
        logger.warning("audit alert failed for entry %s", entry.pk)


def snapshot(obj):
    values = {}
    for field in obj._meta.concrete_fields:
        if field.name not in IGNORED_FIELDS:
            value = field.value_from_object(obj)
            values[field.name] = value if value is None or isinstance(value, bool) else str(field.to_python(value))
    return values


def difference(before, after):
    changes = {}
    for key in after:
        if before.get(key) != after[key]:
            hidden = key in HIDDEN_FIELDS
            changes[key] = ["***", "***"] if hidden else [before.get(key), after[key]]
    return changes


def before_save(sender, instance, raw=False, **kwargs):
    old = sender._base_manager.filter(pk=instance.pk).first() if instance.pk and not raw else None
    instance._audit_before = snapshot(old) if old else None


def after_save(sender, instance, created, raw=False, **kwargs):
    if raw:
        return
    before = getattr(instance, "_audit_before", None) or {}
    changes = difference(before, snapshot(instance))
    if created:
        changes = {key: pair for key, pair in changes.items() if pair[1] not in (None, "")}
    if created or changes:
        record("created" if created else "updated", instance, changes)


def after_delete(sender, instance, **kwargs):
    record("deleted", instance, difference({}, snapshot(instance)))


def protect_paid_payroll(sender, instance, **kwargs):
    from django.core.exceptions import ValidationError
    if sender._base_manager.filter(pk=instance.pk, paid=True).exists():
        raise ValidationError("Paid payroll is locked and cannot be deleted.")


def membership_changed(sender, instance, action, reverse, model, pk_set, **kwargs):
    if action in ("post_add", "post_remove") and pk_set:
        names = sorted(str(obj) for obj in model._base_manager.filter(pk__in=pk_set))
        record("access_granted" if action == "post_add" else "access_removed", instance, {"items": [None, names]})
    elif action == "pre_clear":
        record("access_removed", instance, {"items": [None, "all"]})


def login_failed(sender, credentials, request=None, **kwargs):
    record("login_failed", name=str(credentials.get("username", ""))[:150])


def connect():
    from django.contrib.auth.models import Group
    from django_otp.plugins.otp_totp.models import TOTPDevice

    from . import models
    User = get_user_model()
    audited = [models.Department, models.Employee, models.Holiday, models.Attendance,
               models.LeaveRequest, models.Payroll, models.EmployeeDocument, models.Announcement,
               models.PayComponent, models.SalaryComponent, models.ChecklistTemplate,
               models.AttendanceRegularization, User, Group]
    for model in audited:
        uid = f"audit.{model._meta.label_lower}"
        pre_save.connect(before_save, sender=model, dispatch_uid=uid)
        post_save.connect(after_save, sender=model, dispatch_uid=uid)
        post_delete.connect(after_delete, sender=model, dispatch_uid=uid)
    post_delete.connect(lambda instance, **kw: record("mfa_removed", name=str(instance.user)),
                        sender=TOTPDevice, weak=False, dispatch_uid="audit.totp")
    pre_delete.connect(protect_paid_payroll, sender=models.Payroll, dispatch_uid="payroll.lock")
    for through in (User.groups.through, User.user_permissions.through, Group.permissions.through):
        m2m_changed.connect(membership_changed, sender=through, dispatch_uid=f"audit.{through._meta.label_lower}")
    user_logged_in.connect(lambda user, **kw: record("login", user, actor=user),
                           weak=False, dispatch_uid="audit.login")
    user_logged_out.connect(lambda user, **kw: user and record("logout", user, actor=user),
                            weak=False, dispatch_uid="audit.logout")
    user_login_failed.connect(login_failed, dispatch_uid="audit.login_failed")
