"""Additional product models: documents, pay components, announcements,
notifications, onboarding/offboarding checklists, attendance regularization.

Kept in a second module for readability; imported into core.models so the app
label and migrations are unchanged.
"""
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from .tenancy import TenantOwned


def document_path(instance, filename):
    return f"employee_docs/{instance.employee_id}/{uuid.uuid4().hex}/{filename}"


class EmployeeDocument(TenantOwned):
    class Category(models.TextChoices):
        CONTRACT = "contract", "Contract / offer"
        ID = "id", "ID proof"
        CERTIFICATE = "certificate", "Certificate"
        PAYROLL = "payroll", "Payroll"
        OTHER = "other", "Other"

    employee = models.ForeignKey("Employee", on_delete=models.CASCADE, related_name="documents")
    title = models.CharField(max_length=150)
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.OTHER)
    file = models.FileField(upload_to=document_path, validators=[FileExtensionValidator(
        ["pdf", "png", "jpg", "jpeg", "doc", "docx", "xls", "xlsx", "txt"])])
    visible_to_employee = models.BooleanField(default=True, help_text="Can the employee see this in their portal?")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, editable=False, related_name="+")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantOwned.Meta):
        ordering = ["-uploaded_at"]

    def clean(self):
        limit = settings.MAX_UPLOAD_MB * 1024 * 1024
        if self.file and self.file.size > limit:
            raise ValidationError({"file": f"File is larger than {settings.MAX_UPLOAD_MB} MB."})

    @property
    def filename(self):
        return self.file.name.rsplit("/", 1)[-1]

    def __str__(self):
        return self.title


class PayComponent(TenantOwned):
    """A reusable earning or deduction, e.g. HRA, Provident Fund, Professional Tax."""
    class Kind(models.TextChoices):
        EARNING = "earning", "Earning"
        DEDUCTION = "deduction", "Deduction"

    name = models.CharField(max_length=60)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    taxable = models.BooleanField(default=True)
    active = models.BooleanField(default=True)

    class Meta(TenantOwned.Meta):
        ordering = ["kind", "name"]
        constraints = [models.UniqueConstraint(fields=["organization", "name"], name="unique_paycomponent_name")]

    def __str__(self):
        return self.name


class SalaryComponent(TenantOwned):
    """A recurring component on an employee's salary structure."""
    employee = models.ForeignKey("Employee", on_delete=models.CASCADE, related_name="salary_components")
    component = models.ForeignKey(PayComponent, on_delete=models.PROTECT, related_name="+")
    amount = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])

    class Meta(TenantOwned.Meta):
        ordering = ["component__kind", "component__name"]
        constraints = [models.UniqueConstraint(fields=["employee", "component"], name="unique_salary_component")]

    def __str__(self):
        return f"{self.employee} · {self.component}"


class PayrollComponent(models.Model):
    """A frozen snapshot of a component on one payslip (name kept even if the
    catalogue entry later changes)."""
    payroll = models.ForeignKey("Payroll", on_delete=models.CASCADE, related_name="lines")
    name = models.CharField(max_length=60)
    kind = models.CharField(max_length=10, choices=PayComponent.Kind.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        ordering = ["kind", "name"]

    def __str__(self):
        return f"{self.name}: {self.amount}"


class PayrollProfile(models.Model):
    """Per-employee statutory payroll settings (India). Accessed via the
    employee, which is already tenant-scoped, so it needs no tenant key."""

    class Regime(models.TextChoices):
        NEW = "new", "New regime"
        OLD = "old", "Old regime"

    PT_STATE_CHOICES = [("", "No professional tax")] + [
        (code, name) for code, name in [
            ("KA", "Karnataka"), ("MH", "Maharashtra"), ("WB", "West Bengal"),
            ("TN", "Tamil Nadu"), ("TG", "Telangana"), ("AP", "Andhra Pradesh"),
            ("GJ", "Gujarat"), ("MP", "Madhya Pradesh")]]

    employee = models.OneToOneField("Employee", on_delete=models.CASCADE, related_name="payroll_profile")
    pan = models.CharField("PAN", max_length=10, blank=True)
    uan = models.CharField("UAN", max_length=12, blank=True, help_text="PF Universal Account Number.")
    pf_account_number = models.CharField(max_length=30, blank=True)
    esi_number = models.CharField(max_length=20, blank=True)
    tax_regime = models.CharField(max_length=3, choices=Regime.choices, default=Regime.NEW)
    pt_state = models.CharField("Professional-tax state", max_length=2, blank=True,
                                choices=PT_STATE_CHOICES)
    pf_enabled = models.BooleanField("Provident Fund", default=True)
    pf_on_ceiling = models.BooleanField("Cap PF at wage ceiling", default=True,
                                        help_text="Contribute on ₹15,000 rather than full basic.")
    chapter_via_declared = models.DecimalField("Chapter VI-A declared", max_digits=12, decimal_places=2,
                                               default=0, validators=[MinValueValidator(0)],
                                               help_text="80C/80D etc. Used only in the old regime.")

    def __str__(self):
        return f"Payroll profile: {self.employee}"


class PayrollStatutory(models.Model):
    """Frozen statutory breakdown for one payslip (India)."""
    payroll = models.OneToOneField("Payroll", on_delete=models.CASCADE, related_name="statutory")
    regime = models.CharField(max_length=3, default="new")
    pf_wages = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    pf_employee = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    pf_employer_epf = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    pf_employer_eps = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    esi_applicable = models.BooleanField(default=False)
    esi_wages = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    esi_employee = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    esi_employer = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    professional_tax = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tds = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    taxable_income = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    computed_at = models.DateTimeField(auto_now=True)

    @property
    def employee_deductions(self):
        return self.pf_employee + self.esi_employee + self.professional_tax + self.tds

    @property
    def employer_contributions(self):
        return self.pf_employer_epf + self.pf_employer_eps + self.esi_employer

    @property
    def ctc_month(self):
        """Monthly cost to company = gross + employer statutory contributions."""
        return self.payroll.gross_salary + self.employer_contributions

    def __str__(self):
        return f"Statutory: {self.payroll}"


class Announcement(TenantOwned):
    title = models.CharField(max_length=150)
    body = models.TextField(max_length=4000)
    pinned = models.BooleanField(default=False)
    starts_on = models.DateField(default=timezone.localdate)
    expires_on = models.DateField(null=True, blank=True, help_text="Optional. Hidden after this date.")
    posted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, editable=False, related_name="+")
    posted_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantOwned.Meta):
        ordering = ["-pinned", "-starts_on", "-pk"]

    def clean(self):
        if self.expires_on and self.expires_on < self.starts_on:
            raise ValidationError({"expires_on": "Expiry cannot be before the start date."})

    def __str__(self):
        return self.title


class Notification(TenantOwned):
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    text = models.CharField(max_length=255)
    url = models.CharField(max_length=200, blank=True)
    level = models.CharField(max_length=10, default="info")
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantOwned.Meta):
        ordering = ["-pk"]
        indexes = [models.Index(fields=["recipient", "read_at"], name="notif_inbox")]

    def __str__(self):
        return self.text


class ChecklistTemplate(TenantOwned):
    class Stage(models.TextChoices):
        ONBOARDING = "onboarding", "Onboarding"
        OFFBOARDING = "offboarding", "Offboarding"

    name = models.CharField(max_length=100)
    stage = models.CharField(max_length=12, choices=Stage.choices, default=Stage.ONBOARDING)
    active = models.BooleanField(default=True)

    class Meta(TenantOwned.Meta):
        ordering = ["stage", "name"]

    def __str__(self):
        return self.name


class ChecklistTemplateItem(models.Model):
    template = models.ForeignKey(ChecklistTemplate, on_delete=models.CASCADE, related_name="items")
    text = models.CharField(max_length=200)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "pk"]

    def __str__(self):
        return self.text


class EmployeeChecklist(TenantOwned):
    employee = models.ForeignKey("Employee", on_delete=models.CASCADE, related_name="checklists")
    template = models.ForeignKey(ChecklistTemplate, on_delete=models.PROTECT, related_name="+")
    stage = models.CharField(max_length=12, choices=ChecklistTemplate.Stage.choices)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantOwned.Meta):
        ordering = ["-pk"]

    @property
    def progress(self):
        items = list(self.items.all())
        done = sum(i.done for i in items)
        return {"done": done, "total": len(items), "percent": round(done / len(items) * 100) if items else 0}

    def __str__(self):
        return f"{self.get_stage_display()} · {self.employee}"


class EmployeeChecklistItem(models.Model):
    checklist = models.ForeignKey(EmployeeChecklist, on_delete=models.CASCADE, related_name="items")
    text = models.CharField(max_length=200)
    order = models.PositiveIntegerField(default=0)
    done = models.BooleanField(default=False)
    done_at = models.DateTimeField(null=True, blank=True, editable=False)
    done_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                editable=False, related_name="+")

    class Meta:
        ordering = ["order", "pk"]

    def __str__(self):
        return self.text


class AttendanceRegularization(TenantOwned):
    """An employee's request to add or correct an attendance record for a past day."""
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    employee = models.ForeignKey("Employee", on_delete=models.CASCADE, related_name="regularizations")
    date = models.DateField()
    requested_status = models.CharField(max_length=10)
    check_in = models.TimeField(null=True, blank=True)
    check_out = models.TimeField(null=True, blank=True)
    reason = models.CharField(max_length=300)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    submitted_at = models.DateTimeField(auto_now_add=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   editable=False, related_name="+")

    class Meta(TenantOwned.Meta):
        ordering = ["-submitted_at"]
        permissions = [("decide_regularization", "Can approve or reject attendance regularizations")]

    def clean(self):
        from .models import Attendance
        if self.date and self.date > timezone.localdate():
            raise ValidationError({"date": "You can only regularize a past date."})
        if self.requested_status not in Attendance.Status.values:
            raise ValidationError({"requested_status": "Invalid status."})
        if self.employee_id and self.date:
            problem = self.employee.employment_error(self.date)
            if problem:
                raise ValidationError({"date": problem})

    def __str__(self):
        return f"{self.employee} – {self.date}"
