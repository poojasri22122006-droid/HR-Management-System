from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from .models_org import Invoice, Membership, Organization, Subscription  # noqa: F401
from .tenancy import TenantOwned, get_current_organization

MAX_LEAVE_SPAN = 366


def exists_ignoring_case(instance, field):
    """Uniqueness that behaves the same on SQLite and MySQL."""
    value = getattr(instance, field)
    return bool(value) and type(instance).objects.filter(
        **{f"{field}__iexact": value}).exclude(pk=instance.pk).exists()


class Department(TenantOwned):
    name = models.CharField(max_length=100)
    description = models.CharField(max_length=250, blank=True)

    class Meta(TenantOwned.Meta):
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["organization", "name"], name="unique_department_name")]

    def clean(self):
        if exists_ignoring_case(self, "name"):
            raise ValidationError({"name": "A department with this name already exists."})

    def __str__(self):
        return self.name


class Employee(TenantOwned):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        INACTIVE = "inactive", "Inactive"

    employee_id = models.CharField(max_length=20, verbose_name="Employee ID")
    first_name = models.CharField(max_length=80)
    last_name = models.CharField(max_length=80, blank=True)
    email = models.EmailField()
    phone = models.CharField(max_length=30, blank=True)
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="employees")
    designation = models.CharField(max_length=100)
    manager = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="reports")
    joined_on = models.DateField(default=timezone.localdate)
    left_on = models.DateField(null=True, blank=True, verbose_name="Last working day")
    monthly_salary = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                null=True, blank=True, related_name="employee_profile")

    class Meta(TenantOwned.Meta):
        ordering = ["employee_id"]
        permissions = [("view_salary", "Can view employee salary")]
        constraints = [
            models.UniqueConstraint(fields=["organization", "employee_id"], name="unique_employee_id"),
            models.UniqueConstraint(fields=["organization", "email"], name="unique_employee_email"),
        ]

    @property
    def full_name(self):
        return (self.first_name + " " + self.last_name).strip()

    def clean(self):
        errors = {}
        if exists_ignoring_case(self, "employee_id"):
            errors["employee_id"] = "An employee with this ID already exists."
        if exists_ignoring_case(self, "email"):
            errors["email"] = "An employee with this email already exists."
        if self.left_on and self.joined_on and self.left_on < self.joined_on:
            errors["left_on"] = "Last working day cannot be before the joining date."
        if self.status == self.Status.INACTIVE and not self.left_on:
            errors["left_on"] = "Enter the last working day for an inactive employee."
        if self._reports_to_self():
            errors["manager"] = "This would make the employee report to themselves."
        if errors:
            raise ValidationError(errors)

    def _reports_to_self(self):
        if not self.pk:
            return False
        seen, manager = set(), self.manager
        while manager and manager.pk not in seen:
            if manager.pk == self.pk:
                return True
            seen.add(manager.pk)
            manager = manager.manager
        return False

    def employment_error(self, start, end=None):
        """Why a record for these dates is not valid for this person, or None."""
        if start < self.joined_on:
            return f"This is before the employee joined ({self.joined_on:%d %b %Y})."
        if self.left_on and (end or start) > self.left_on:
            return f"This is after the employee's last working day ({self.left_on:%d %b %Y})."
        if self.status == self.Status.INACTIVE and not self.left_on:
            return "This employee is inactive."
        return None

    def __str__(self):
        return f"{self.employee_id} • {self.full_name}"


class Holiday(TenantOwned):
    date = models.DateField()
    name = models.CharField(max_length=100)

    class Meta(TenantOwned.Meta):
        ordering = ["-date"]
        constraints = [models.UniqueConstraint(fields=["organization", "date"], name="unique_holiday_date")]

    def __str__(self):
        return f"{self.name} ({self.date:%d %b %Y})"


def working_dates(start, end, holidays=None):
    """Dates from start to end that are neither weekends nor holidays."""
    if holidays is None:
        holidays = set(Holiday.objects.filter(date__range=(start, end)).values_list("date", flat=True))
    span = (start + timedelta(days=n) for n in range((end - start).days + 1))
    return [day for day in span if day.weekday() not in settings.WEEKEND_DAYS and day not in holidays]


class Attendance(TenantOwned):
    class Status(models.TextChoices):
        PRESENT = "present", "Present"
        ABSENT = "absent", "Absent"
        HALF_DAY = "half_day", "Half day"
        LEAVE = "leave", "On leave"

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="attendance")
    date = models.DateField(default=timezone.localdate)
    status = models.CharField(max_length=10, choices=Status.choices)
    check_in = models.TimeField(null=True, blank=True)
    check_out = models.TimeField(null=True, blank=True)
    remarks = models.CharField(max_length=200, blank=True)

    class Meta(TenantOwned.Meta):
        ordering = ["-date", "employee__employee_id"]
        verbose_name_plural = "attendance"
        constraints = [models.UniqueConstraint(fields=["employee", "date"], name="unique_daily_attendance")]

    def clean(self):
        if self.check_out and (not self.check_in or self.check_out < self.check_in):
            raise ValidationError({"check_out": "Check-out must be after check-in."})
        if not self.date:
            return
        if self.date > timezone.localdate():
            raise ValidationError({"date": "Attendance cannot be recorded for a future date."})
        if not self.employee_id:
            return
        problem = self.employee.employment_error(self.date)
        if problem:
            raise ValidationError({"date": problem})
        if self.status and self.status != self.Status.LEAVE and self.employee.leaves.filter(
                status=LeaveRequest.Status.APPROVED, start_date__lte=self.date, end_date__gte=self.date).exists():
            raise ValidationError({"status": "This employee is on approved leave on this date. "
                                             "Cancel the leave first if they worked."})

    def __str__(self):
        return f"{self.employee} – {self.date}"


class LeaveRequest(TenantOwned):
    class Type(models.TextChoices):
        CASUAL = "casual", "Casual"
        SICK = "sick", "Sick"
        ANNUAL = "annual", "Annual"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"

    OPEN = (Status.PENDING, Status.APPROVED)

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="leaves")
    leave_type = models.CharField(max_length=10, choices=Type.choices)
    start_date = models.DateField()
    end_date = models.DateField()
    reason = models.TextField(max_length=500)
    half_day = models.BooleanField(default=False, help_text="A single-day request taken as a half day.")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    submitted_at = models.DateTimeField(auto_now_add=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                   null=True, blank=True, editable=False, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta(TenantOwned.Meta):
        ordering = ["-submitted_at"]
        permissions = [("decide_leaverequest", "Can approve or reject leave requests")]
        constraints = [models.CheckConstraint(condition=models.Q(end_date__gte=models.F("start_date")), name="valid_leave_dates")]

    def working_days(self, holidays=None):
        days = len(working_dates(self.start_date, self.end_date, holidays))
        if self.half_day and days:
            return Decimal("0.5")
        return Decimal(days)

    def clean(self):
        if not (self.start_date and self.end_date):
            return
        if self.end_date < self.start_date:
            raise ValidationError({"end_date": "End date must be on or after start date."})
        if (self.end_date - self.start_date).days >= MAX_LEAVE_SPAN:
            raise ValidationError({"end_date": "A single request cannot be longer than one year."})
        if self.half_day and self.start_date != self.end_date:
            raise ValidationError({"half_day": "A half day applies to a single date only."})
        if not self.employee_id or self.leave_type not in self.Type.values or self.status not in self.OPEN:
            return
        problem = self.employee.employment_error(self.start_date, self.end_date)
        if problem:
            raise ValidationError({"start_date": problem})
        if self.employee.leaves.filter(start_date__lte=self.end_date, end_date__gte=self.start_date,
                                       status__in=self.OPEN).exclude(pk=self.pk).exists():
            raise ValidationError("There is already a pending or approved leave request for these dates.")
        self._check_balance()

    def _check_balance(self):
        from .services import leave_balance
        days = working_dates(self.start_date, self.end_date)
        if not days:
            raise ValidationError("These dates are all weekends or holidays, so no leave is needed.")
        for year in sorted({day.year for day in days}):
            wanted = Decimal("0.5") if self.half_day else Decimal(sum(day.year == year for day in days))
            available = leave_balance(self.employee, self.leave_type, year, exclude=self.pk)["available"]
            if available is not None and wanted > available:
                raise ValidationError(f"Not enough {self.get_leave_type_display().lower()} leave for {year}: "
                                      f"{wanted} day(s) requested, {max(available, 0)} available.")

    def __str__(self):
        return f"{self.employee} – {self.start_date}"


class Payroll(TenantOwned):
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="payroll")
    month = models.DateField(help_text="Choose the first day of the salary month.")
    basic_salary = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    allowances = models.DecimalField(max_digits=12, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    deductions = models.DecimalField(max_digits=12, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    paid = models.BooleanField(default=False, editable=False)
    paid_at = models.DateTimeField(null=True, blank=True, editable=False)
    paid_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                null=True, blank=True, editable=False, related_name="+")

    class Meta(TenantOwned.Meta):
        ordering = ["-month", "employee__employee_id"]
        verbose_name_plural = "payroll"
        constraints = [
            models.UniqueConstraint(fields=["employee", "month"], name="unique_monthly_payroll"),
            # SQLite compares decimals as floats. The half-paisa tolerance absorbs
            # that rounding; amounts have two decimals, so it can never hide a real excess.
            models.CheckConstraint(name="valid_net_pay", condition=models.Q(
                deductions__lte=models.F("basic_salary") + models.F("allowances") + Decimal("0.005"))),
        ]

    def _component_totals(self):
        earnings = deductions = Decimal(0)
        if self.pk is None:
            return earnings, deductions
        for line in self.lines.all():
            if line.kind == "earning":
                earnings += line.amount
            else:
                deductions += line.amount
        return earnings, deductions

    @property
    def gross_salary(self):
        return self.basic_salary + self.allowances + self._component_totals()[0]

    @property
    def statutory_deductions(self):
        """Employee-side statutory deductions (PF/ESI/PT/TDS), if computed."""
        statutory = getattr(self, "statutory", None)
        return statutory.employee_deductions if statutory else Decimal(0)

    @property
    def total_deductions(self):
        return self.deductions + self._component_totals()[1] + self.statutory_deductions

    @property
    def net_salary(self):
        return self.gross_salary - self.total_deductions

    def clean(self):
        if self.month and self.month.day != 1:
            raise ValidationError({"month": "Choose the first day of the month."})
        if self.month and self.month > timezone.localdate():
            raise ValidationError({"month": "Payroll cannot be recorded for a future month."})
        if self.month and self.employee_id:
            joined_month = self.employee.joined_on.replace(day=1)
            problem = self.employee.employment_error(max(self.month, self.employee.joined_on)
                                                     if self.month == joined_month else self.month)
            if problem:
                raise ValidationError({"month": problem})
        if all(v is not None for v in (self.basic_salary, self.allowances, self.deductions)):
            if self.net_salary < 0:
                raise ValidationError({"deductions": "Deductions cannot exceed total earnings."})

    def save(self, *args, **kwargs):
        if self.pk and Payroll.objects.filter(pk=self.pk, paid=True).exists():
            raise ValidationError("Paid payroll is locked. Correct it with an adjustment in the next month.")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.employee} – {self.month:%B %Y}"


class AppendOnlyQuerySet(models.QuerySet):
    def _refuse(self, *args, **kwargs):
        raise PermissionError("The audit log is append-only.")

    update = delete = bulk_update = _refuse


class TenantAuditManager(models.Manager.from_queryset(AppendOnlyQuerySet)):
    """Append-only, and scoped to the current organization when one is set."""

    def get_queryset(self):
        qs = super().get_queryset()
        org = get_current_organization()
        return qs.filter(organization=org) if org is not None else qs


class AuditLog(models.Model):
    """One security- or data-relevant event. Written by core.audit only."""
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    # Plain values rather than a foreign key: history outlives the account.
    actor_id = models.BigIntegerField(null=True, blank=True)
    actor_name = models.CharField(max_length=150, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    request_id = models.CharField(max_length=32, blank=True)
    action = models.CharField(max_length=30, db_index=True)
    object_type = models.CharField(max_length=50, blank=True)
    object_id = models.CharField(max_length=50, blank=True)
    object_name = models.CharField(max_length=200, blank=True)
    changes = models.JSONField(default=dict, blank=True)
    # Nullable: some events (e.g. a failed login before the tenant is known) have no org.
    organization = models.ForeignKey("core.Organization", on_delete=models.CASCADE,
                                     null=True, blank=True, editable=False, related_name="+")

    objects = TenantAuditManager()
    # Unscoped append-only view for system/cross-tenant events (e.g. failed logins).
    all_objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        ordering = ["-pk"]
        default_permissions = ("view",)
        verbose_name = "audit log entry"
        verbose_name_plural = "audit log"
        indexes = [models.Index(fields=["object_type", "object_id"], name="audit_object")]

    def save(self, *args, **kwargs):
        if self.pk:
            raise PermissionError("The audit log is append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("The audit log is append-only.")

    def __str__(self):
        return f"{self.action} {self.object_name}".strip()


from .models_ats import (  # noqa: E402
    Application,
    ApplicationNote,
    Candidate,
    Interview,
    JobPosting,
)
from .models_hr import (  # noqa: E402  (placed last: these models reference the ones above
    Announcement,
    AttendanceRegularization,
    ChecklistTemplate,
    ChecklistTemplateItem,
    EmployeeChecklist,
    EmployeeChecklistItem,
    EmployeeDocument,
    Notification,
    PayComponent,
    PayrollComponent,
    PayrollProfile,
    PayrollStatutory,
    SalaryComponent,
)
from .models_perf import (  # noqa: E402
    Goal,
    Review,
    ReviewCycle,
)

__all__ = [
    "Department", "Employee", "Holiday", "Attendance", "LeaveRequest", "Payroll", "AuditLog",
    "working_dates", "Announcement", "AttendanceRegularization", "ChecklistTemplate",
    "ChecklistTemplateItem", "EmployeeChecklist", "EmployeeChecklistItem", "EmployeeDocument",
    "Notification", "PayComponent", "PayrollComponent", "SalaryComponent",
    "PayrollProfile", "PayrollStatutory",
    "Application", "ApplicationNote", "Candidate", "Interview", "JobPosting",
    "Goal", "Review", "ReviewCycle",
    "Organization", "Membership", "Subscription", "Invoice",
]
