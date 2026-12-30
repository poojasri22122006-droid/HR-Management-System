"""Business operations. Each runs in a transaction and locks the rows it decides on.

Rule failures raise ValidationError, which views turn into messages.
"""
from datetime import date
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from . import audit
from .models import Attendance, Employee, Holiday, LeaveRequest, Payroll, working_dates
from .policies import can_decide_leave, can_process_payroll, is_self

# --- Leave ------------------------------------------------------------------------

def _accrued_entitlement(employee, leave_type, year):
    """Base annual entitlement for a type, optionally accrued month-by-month and
    pro-rated for someone who joined part-way through the year."""
    base = settings.LEAVE_ENTITLEMENTS.get(leave_type)
    if base is None:
        return None
    base = Decimal(base)
    today = timezone.localdate()
    start_month = employee.joined_on.month if employee.joined_on.year == year else 1
    if year > today.year:
        months = 0
    elif year < today.year:
        months = 12 - start_month + 1
    elif settings.LEAVE_MONTHLY_ACCRUAL:
        months = today.month - start_month + 1
    else:
        months = 12 - start_month + 1
    months = max(0, min(12, months))
    if settings.LEAVE_MONTHLY_ACCRUAL or employee.joined_on.year == year:
        accrued = (base * months / 12).quantize(Decimal("0.5"))
    else:
        accrued = base
    return accrued


def _carried_forward(employee, leave_type, year):
    cap = settings.LEAVE_CARRY_FORWARD.get(leave_type, 0)
    # Stop at the join year: there is no balance to carry from before someone joined.
    if not cap or year - 1 < employee.joined_on.year:
        return Decimal(0)
    prev = leave_balance(employee, leave_type, year - 1)
    if prev["available"] is None:
        return Decimal(0)
    return max(Decimal(0), min(Decimal(cap), Decimal(prev["available"])))


def leave_balance(employee, leave_type, year, exclude=None):
    """Entitlement, days used (approved or pending) and days available in a year.
    Entitlement includes accrual and carry-forward where configured."""
    entitled = _accrued_entitlement(employee, leave_type, year)
    first, last = date(year, 1, 1), date(year, 12, 31)
    holidays = set(Holiday.objects.filter(date__range=(first, last)).values_list("date", flat=True))
    requests = employee.leaves.filter(leave_type=leave_type, status__in=LeaveRequest.OPEN,
                                      start_date__lte=last, end_date__gte=first).exclude(pk=exclude)
    used = Decimal(0)
    for r in requests:
        days = Decimal(len(working_dates(max(r.start_date, first), min(r.end_date, last), holidays)))
        if r.half_day and days:
            days = Decimal("0.5")
        used += days
    carried = _carried_forward(employee, leave_type, year) if entitled is not None else Decimal(0)
    total = None if entitled is None else entitled + carried
    return {"type": LeaveRequest.Type(leave_type).label, "entitled": total, "accrued": entitled,
            "carried": carried, "used": used, "available": None if total is None else total - used}


def leave_balances(employee, year=None):
    year = year or timezone.localdate().year
    return [leave_balance(employee, leave_type, year) for leave_type in settings.LEAVE_ENTITLEMENTS]


def lock_employee(pk):
    """Serialise work on one employee, so parallel requests cannot both pass a check."""
    return Employee.objects.select_for_update().get(pk=pk)


@transaction.atomic
def submit_leave(leave):
    lock_employee(leave.employee_id)
    leave.full_clean()
    leave.save()
    return leave


@transaction.atomic
def decide_leave(user, pk, decision):
    leave = LeaveRequest.objects.select_for_update().select_related("employee__manager").get(pk=pk)
    if not can_decide_leave(user, leave):
        raise PermissionDenied
    if leave.status != LeaveRequest.Status.PENDING:
        raise ValidationError("This request has already been reviewed.")
    if decision == LeaveRequest.Status.APPROVED:
        leave.clean()  # Dates, balance or employment may have changed since it was submitted.
        _reconcile_attendance(leave)
    leave.status, leave.decided_by, leave.decided_at = decision, user, timezone.now()
    leave.save()
    notify(leave.employee, f"Leave request {leave.get_status_display().lower()}",
           f"Your {leave.get_leave_type_display().lower()} leave from {leave.start_date:%d %b %Y} to "
           f"{leave.end_date:%d %b %Y} was {leave.get_status_display().lower()}.")
    return leave


def _reconcile_attendance(leave):
    days = leave.employee.attendance.select_for_update().filter(date__range=(leave.start_date, leave.end_date))
    worked = [d for d in days if d.status in (Attendance.Status.PRESENT, Attendance.Status.HALF_DAY)]
    if worked:
        raise ValidationError(f"Attendance shows the employee worked on {worked[0].date:%d %b %Y}. "
                              "Correct the attendance record first.")
    for day in days:
        if day.status == Attendance.Status.ABSENT:
            day.status = Attendance.Status.LEAVE
            day.save()


@transaction.atomic
def cancel_leave(user, pk):
    leave = LeaveRequest.objects.select_for_update().select_related("employee__manager").get(pk=pk)
    own = is_self(user, leave.employee)
    if not own and not can_decide_leave(user, leave):
        raise PermissionDenied
    if leave.status not in LeaveRequest.OPEN:
        raise ValidationError("This request is already closed.")
    if own and leave.status == LeaveRequest.Status.APPROVED and leave.start_date <= timezone.localdate():
        raise ValidationError("This leave has started. Ask HR to cancel it.")
    leave.status = LeaveRequest.Status.CANCELLED
    leave.save()
    return leave


# --- Attendance -------------------------------------------------------------------

@transaction.atomic
def clock(employee, direction):
    lock_employee(employee.pk)
    now = timezone.localtime().time().replace(microsecond=0)
    today = Attendance.objects.filter(employee=employee, date=timezone.localdate()).first()
    if direction == "in":
        if today:
            raise ValidationError("Your attendance for today is already recorded.")
        today = Attendance(employee=employee, status=Attendance.Status.PRESENT, check_in=now)
    else:
        if not today or not today.check_in:
            raise ValidationError("Check in first.")
        if today.check_out:
            raise ValidationError("You have already checked out today.")
        today.check_out = now
    today.full_clean()
    today.save()
    return today


# --- Payroll ----------------------------------------------------------------------

@transaction.atomic
def generate_payroll(month):
    """Create an unpaid record at standard salary for everyone who lacks one."""
    created = skipped = 0
    have = set(Payroll.objects.filter(month=month).values_list("employee_id", flat=True))
    for employee in Employee.objects.select_for_update().exclude(pk__in=have):
        payroll = Payroll(employee=employee, month=month, basic_salary=employee.monthly_salary,
                          allowances=Decimal(0), deductions=Decimal(0))
        try:
            payroll.full_clean()
        except ValidationError:
            skipped += 1  # Not employed in that month.
            continue
        payroll.save()
        from .services_payroll import finalize_payroll
        finalize_payroll(payroll)
        created += 1
    return created, skipped


@transaction.atomic
def mark_paid(user, payrolls):
    """Mark unpaid records paid. The user's own record is left for somebody else."""
    paid = skipped = 0
    for payroll in payrolls.select_for_update().select_related("employee").filter(paid=False):
        if not can_process_payroll(user, payroll.employee):
            skipped += 1
            continue
        payroll.paid, payroll.paid_at, payroll.paid_by = True, timezone.now(), user
        payroll.save()
        notify(payroll.employee, f"Payslip for {payroll.month:%B %Y}",
               f"Your payslip for {payroll.month:%B %Y} is available in PeopleHub.")
        paid += 1
    return paid, skipped


# --- Accounts ---------------------------------------------------------------------

@transaction.atomic
def invite(employee_pk, build_url):
    """Create the employee's login, or renew an unused invitation.

    Returns a single-use link for choosing a password. It is only ever issued
    for an ordinary account that has no password yet, so it cannot be used to
    take over somebody's existing account.
    """
    employee = lock_employee(employee_pk)
    User = get_user_model()
    if employee.status != Employee.Status.ACTIVE:
        raise ValidationError("Only active employees can be invited.")
    user = employee.user
    if user is None:
        username = employee.email.lower()
        if User.objects.filter(username__iexact=username).exists():
            raise ValidationError("An account with this email already exists. Link it from the edit page.")
        user = User(username=username, email=username, first_name=employee.first_name[:150],
                    last_name=employee.last_name[:150])
        user.set_unusable_password()
        user.save()
        employee.user = user
        employee.save()
    elif user.has_usable_password() or user.is_staff or user.is_superuser or user.groups.exists():
        raise ValidationError("This account is already set up. The employee can use “Forgot password”.")
    audit.record("invited", employee)
    link = build_url(reverse("password_reset_confirm", args=[
        urlsafe_base64_encode(force_bytes(user.pk)), default_token_generator.make_token(user)]))
    if settings.EMAIL_ENABLED:
        notify(employee, "Set up your PeopleHub account",
               f"Hello {employee.first_name},\n\nChoose your password within 24 hours:\n{link}")
    return link


def sync_account(employee):
    """Close a leaver's login (which also ends their sessions); reopen it on return."""
    user = employee.user
    if user is None or user.is_superuser:
        return
    active = employee.status == Employee.Status.ACTIVE
    if user.is_active != active:
        user.is_active = active
        user.save()


def notify(employee, subject, body):
    """Email after commit. A mail outage must not undo or block HR work."""
    if settings.EMAIL_ENABLED:
        transaction.on_commit(lambda: send_mail(subject, body, None, [employee.email], fail_silently=True))
