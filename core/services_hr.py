"""Operations for the product modules. Transactional; emit notifications/audit."""

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from . import audit
from .models import (
    Announcement,
    Attendance,
    AttendanceRegularization,
    Employee,
    EmployeeChecklist,
    Membership,
    Notification,
    PayrollComponent,
)
from .policies import is_manager_of, is_self
from .tenancy import get_current_organization

# --- Notifications --------------------------------------------------------------

def _organization_for(user):
    """A notification belongs to the recipient's tenant (fall back to the active
    request tenant), so it's correct even when raised outside a web request."""
    org = get_current_organization()
    if org is not None:
        return org
    membership = Membership.objects.filter(user=user).first()
    if membership:
        return membership.organization
    profile = getattr(user, "employee_profile", None)
    return profile.organization if profile else None


def notify_user(user, text, url="", level="info"):
    if user_id := getattr(user, "pk", None):
        org = _organization_for(user)
        if org is not None:
            Notification.objects.create(recipient_id=user_id, organization=org,
                                        text=text[:255], url=url, level=level)


def notify_employee(employee, text, url="", level="info"):
    if employee.user_id:
        notify_user(employee.user, text, url, level)


def notify_hr(text, url="", level="info", perm="core.view_auditlog"):
    """Alert HR administrators (used for sensitive-event alerting)."""
    User = get_user_model()
    recipients = User.objects.filter(is_active=True).filter(
        groups__permissions__codename="view_auditlog").distinct()
    for user in recipients:
        notify_user(user, text, url, level)


@transaction.atomic
def mark_notifications_read(user, ids=None):
    qs = user.notifications.filter(read_at__isnull=True)
    if ids:
        qs = qs.filter(pk__in=ids)
    qs.update(read_at=timezone.now())


# --- Payroll components ---------------------------------------------------------

def snapshot_components(payroll):
    """Freeze the employee's recurring components onto a payslip."""
    payroll.lines.all().delete()
    for sc in payroll.employee.salary_components.select_related("component"):
        if sc.component.active:
            PayrollComponent.objects.create(payroll=payroll, name=sc.component.name,
                                            kind=sc.component.kind, amount=sc.amount)


# --- Attendance regularization --------------------------------------------------

@transaction.atomic
def submit_regularization(reg):
    Employee.objects.select_for_update().get(pk=reg.employee_id)
    reg.full_clean()
    reg.save()
    for user in _approvers_for(reg.employee):
        notify_user(user, f"Attendance correction from {reg.employee.full_name} for {reg.date:%d %b}",
                    reverse("records", args=["regularizations"]))
    return reg


def _approvers_for(employee):
    User = get_user_model()
    users = set(User.objects.filter(is_active=True, groups__permissions__codename="decide_regularization"))
    if employee.manager_id and employee.manager.user_id and employee.manager.status == Employee.Status.ACTIVE:
        users.add(employee.manager.user)
    return users


@transaction.atomic
def decide_regularization(user, pk, decision):
    reg = AttendanceRegularization.objects.select_for_update().select_related("employee__manager").get(pk=pk)
    if is_self(user, reg.employee) or not (user.has_perm("core.decide_regularization") or is_manager_of(user, reg.employee)):
        raise PermissionDenied
    if reg.status != AttendanceRegularization.Status.PENDING:
        raise ValidationError("This request has already been reviewed.")
    if decision == "approved":
        record, _ = Attendance.objects.select_for_update().get_or_create(
            employee=reg.employee, date=reg.date, defaults={"status": reg.requested_status})
        record.status, record.check_in, record.check_out = reg.requested_status, reg.check_in, reg.check_out
        record.remarks = "Regularized"
        record.full_clean()
        record.save()
    reg.status, reg.decided_by = decision, user
    reg.save()
    notify_employee(reg.employee, f"Your attendance correction for {reg.date:%d %b} was {decision}.",
                    reverse("portal"))
    return reg


# --- Checklists -----------------------------------------------------------------

@transaction.atomic
def assign_checklist(employee, template):
    checklist = EmployeeChecklist.objects.create(employee=employee, template=template, stage=template.stage)
    for item in template.items.all():
        checklist.items.create(text=item.text, order=item.order)
    audit.record("assigned", checklist)
    return checklist


@transaction.atomic
def toggle_checklist_item(user, item):
    item.done = not item.done
    item.done_at = timezone.now() if item.done else None
    item.done_by = user if item.done else None
    item.save()
    return item


# --- Announcements --------------------------------------------------------------

def active_announcements():
    today = timezone.localdate()
    from django.db.models import Q
    return Announcement.objects.filter(starts_on__lte=today).filter(
        Q(expires_on__isnull=True) | Q(expires_on__gte=today))


@transaction.atomic
def post_announcement(announcement):
    announcement.save()
    notify = active_announcements().filter(pk=announcement.pk).exists()
    if notify:
        User = get_user_model()
        for user in User.objects.filter(is_active=True, employee_profile__status="active"):
            notify_user(user, f"Announcement: {announcement.title}", reverse("announcements"))
    return announcement
