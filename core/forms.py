from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils import timezone

from .models import (  # noqa: F401
    Announcement,
    Attendance,
    AttendanceRegularization,
    Candidate,
    Department,
    Employee,
    EmployeeDocument,
    Goal,
    Holiday,
    Interview,
    JobPosting,
    LeaveRequest,
    Payroll,
    PayrollProfile,
    Review,
    ReviewCycle,
    SalaryComponent,
)

CUR = settings.CURRENCY_SYMBOL


class StyledModelForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field, forms.DateField):
                field.widget = forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})
            if isinstance(field, forms.TimeField):
                field.widget = forms.TimeInput(format="%H:%M", attrs={"type": "time"})
            if isinstance(field.widget, forms.Textarea):
                field.widget.attrs["rows"] = 4


class DepartmentForm(StyledModelForm):
    class Meta:
        model = Department
        fields = ["name", "description"]


class HolidayForm(StyledModelForm):
    class Meta:
        model = Holiday
        fields = ["date", "name"]


class EmployeeForm(StyledModelForm):
    class Meta:
        model = Employee
        fields = ["employee_id", "first_name", "last_name", "email", "phone", "department", "designation",
                  "manager", "joined_on", "monthly_salary", "status", "left_on", "user"]
        labels = {"user": "Login account", "monthly_salary": f"Monthly salary ({CUR})"}
        help_texts = {
            "user": "Leave empty and use “Invite to PeopleHub” on the profile page to create one.",
            "left_on": "Required when the status is Inactive.",
            "manager": "Can view this employee's attendance and decide their leave.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Always include the account already linked, whatever its role, so that
        # saving an unrelated change can never drop the link.
        self.fields["user"].queryset = get_user_model().objects.filter(
            Q(employee_profile=None, is_superuser=False, is_active=True) | Q(pk=self.instance.user_id))
        self.fields["manager"].queryset = Employee.objects.filter(
            Q(status=Employee.Status.ACTIVE) | Q(pk=self.instance.manager_id)).exclude(pk=self.instance.pk)

    def clean_employee_id(self):
        return self.cleaned_data["employee_id"].strip().upper()

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()


class AttendanceForm(StyledModelForm):
    class Meta:
        model = Attendance
        fields = ["employee", "date", "status", "check_in", "check_out", "remarks"]


class LeaveForm(StyledModelForm):
    class Meta:
        model = LeaveRequest
        fields = ["employee", "leave_type", "start_date", "end_date", "half_day", "reason"]


class EmployeeLeaveForm(LeaveForm):
    class Meta(LeaveForm.Meta):
        fields = ["leave_type", "start_date", "end_date", "half_day", "reason"]

    def __init__(self, *args, employee, **kwargs):
        super().__init__(*args, **kwargs)
        # Set before validation, so the model's own rules see the employee.
        self.instance.employee = employee


class PayrollForm(StyledModelForm):
    class Meta:
        model = Payroll
        fields = ["employee", "month", "basic_salary", "allowances", "deductions"]
        labels = {"basic_salary": f"Basic salary ({CUR})", "allowances": f"Allowances ({CUR})", "deductions": f"Deductions ({CUR})"}


class PayrollMonthForm(forms.Form):
    month = forms.DateField(widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
                            help_text="Any day in the salary month.")

    def clean_month(self):
        month = self.cleaned_data["month"].replace(day=1)
        if month > timezone.localdate():
            raise forms.ValidationError("Payroll cannot be processed for a future month.")
        return month


class MFACodeForm(forms.Form):
    code = forms.CharField(label="Authentication code", max_length=16, strip=True, widget=forms.TextInput(
        attrs={"autocomplete": "one-time-code", "autofocus": True}))


class AnnouncementForm(StyledModelForm):
    class Meta:
        model = Announcement
        fields = ["title", "body", "pinned", "starts_on", "expires_on"]


class EmployeeDocumentForm(StyledModelForm):
    class Meta:
        model = EmployeeDocument
        fields = ["title", "category", "file", "visible_to_employee"]


class SalaryComponentForm(StyledModelForm):
    class Meta:
        model = SalaryComponent
        fields = ["component", "amount"]
        labels = {"amount": f"Amount ({CUR})"}

    def __init__(self, *args, employee=None, **kwargs):
        super().__init__(*args, **kwargs)
        if employee is not None:
            self.instance.employee = employee
        from .models import PayComponent
        self.fields["component"].queryset = PayComponent.objects.filter(active=True)


class RegularizationForm(StyledModelForm):
    class Meta:
        model = AttendanceRegularization
        fields = ["date", "requested_status", "check_in", "check_out", "reason"]
        labels = {"requested_status": "Attendance status"}

    def __init__(self, *args, employee, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.employee = employee
        self.fields["requested_status"] = forms.ChoiceField(
            choices=Attendance.Status.choices, label="Attendance status")


# --- Applicant tracking ---------------------------------------------------------

class JobPostingForm(StyledModelForm):
    class Meta:
        model = JobPosting
        fields = ["title", "department", "hiring_manager", "employment_type", "location",
                  "openings", "description", "status"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["hiring_manager"].queryset = Employee.objects.filter(status=Employee.Status.ACTIVE)
        self.fields["hiring_manager"].required = False


class CandidateForm(StyledModelForm):
    class Meta:
        model = Candidate
        fields = ["full_name", "email", "phone", "headline", "source", "resume"]


class ApplicationCreateForm(forms.Form):
    """Add a candidate to a job's pipeline in one step."""
    full_name = forms.CharField(max_length=120)
    email = forms.EmailField()
    phone = forms.CharField(max_length=20, required=False)
    headline = forms.CharField(max_length=150, required=False, label="Current role / summary")
    source = forms.ChoiceField(choices=Candidate.Source.choices, initial=Candidate.Source.DIRECT)
    resume = forms.FileField(required=False)

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()


class InterviewForm(StyledModelForm):
    class Meta:
        model = Interview
        fields = ["round_name", "scheduled_for", "mode", "interviewer"]
        widgets = {"scheduled_for": forms.DateTimeInput(
            format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["scheduled_for"].input_formats = ["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M"]
        self.fields["interviewer"].queryset = get_user_model().objects.filter(is_active=True).order_by("username")
        self.fields["interviewer"].required = False


class FeedbackForm(StyledModelForm):
    class Meta:
        model = Interview
        fields = ["recommendation", "feedback"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["recommendation"].required = True


class HireForm(StyledModelForm):
    class Meta:
        model = Employee
        fields = ["employee_id", "first_name", "last_name", "email", "phone", "department",
                  "designation", "manager", "joined_on", "monthly_salary"]
        labels = {"monthly_salary": f"Monthly salary ({CUR})"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["manager"].queryset = Employee.objects.filter(status=Employee.Status.ACTIVE)
        self.fields["manager"].required = False

    def clean_employee_id(self):
        return self.cleaned_data["employee_id"].strip().upper()

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()


class NoteForm(forms.Form):
    text = forms.CharField(max_length=1000, widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Add a note…"}))


# --- Performance management -----------------------------------------------------

class ReviewCycleForm(StyledModelForm):
    class Meta:
        model = ReviewCycle
        fields = ["name", "period_start", "period_end", "self_review_due", "manager_review_due"]
        widgets = {f: forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
                   for f in ["period_start", "period_end", "self_review_due", "manager_review_due"]}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for f in ["period_start", "period_end", "self_review_due", "manager_review_due"]:
            self.fields[f].input_formats = ["%Y-%m-%d"]


class GoalForm(StyledModelForm):
    class Meta:
        model = Goal
        fields = ["title", "description", "metric", "weight", "progress", "status", "due_on", "cycle"]
        widgets = {"due_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["due_on"].input_formats = ["%Y-%m-%d"]
        self.fields["cycle"].queryset = ReviewCycle.objects.exclude(status=ReviewCycle.Status.CLOSED)
        self.fields["cycle"].required = False


class ReviewForm(StyledModelForm):
    class Meta:
        model = Review
        fields = ["overall_rating", "strengths", "improvements", "comments"]
        widgets = {f: forms.Textarea(attrs={"rows": 3}) for f in ["strengths", "improvements", "comments"]}


# --- Workspace signup -----------------------------------------------------------

class SignupForm(forms.Form):
    company_name = forms.CharField(max_length=120, label="Company name")
    slug = forms.SlugField(max_length=40, label="Workspace address",
                           help_text="lowercase letters, digits and hyphens → <slug>.peoplehub.app")
    full_name = forms.CharField(max_length=120, label="Your name")
    email = forms.EmailField(label="Work email")
    password1 = forms.CharField(widget=forms.PasswordInput, label="Password")
    password2 = forms.CharField(widget=forms.PasswordInput, label="Confirm password")

    def clean_slug(self):
        from .models import Organization
        slug = self.cleaned_data["slug"].lower()
        if Organization.objects.filter(slug=slug).exists():
            raise forms.ValidationError("That workspace address is taken.")
        return slug

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if get_user_model().objects.filter(username=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean(self):
        cleaned = super().clean()
        p1, p2 = cleaned.get("password1"), cleaned.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "The passwords do not match.")
        if p1:
            from django.contrib.auth.password_validation import validate_password
            try:
                validate_password(p1)
            except forms.ValidationError as e:
                self.add_error("password1", e)
        return cleaned


class PayrollProfileForm(StyledModelForm):
    class Meta:
        model = PayrollProfile
        fields = ["pan", "uan", "pf_account_number", "esi_number", "tax_regime",
                  "pt_state", "pf_enabled", "pf_on_ceiling", "chapter_via_declared"]
