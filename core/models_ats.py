"""Applicant tracking (ATS): job postings, candidates, applications moving
through a hiring pipeline, interviews and notes.

Kept in a separate module for readability and imported into core.models, so the
app label and migration history are unchanged.
"""
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, MinValueValidator
from django.db import models

from .tenancy import TenantOwned


def resume_path(instance, filename):
    return f"resumes/{uuid.uuid4().hex}/{filename}"


class JobPosting(TenantOwned):
    class Employment(models.TextChoices):
        FULL_TIME = "full_time", "Full-time"
        PART_TIME = "part_time", "Part-time"
        CONTRACT = "contract", "Contract"
        INTERN = "intern", "Internship"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        OPEN = "open", "Open"
        ON_HOLD = "on_hold", "On hold"
        CLOSED = "closed", "Closed"
        FILLED = "filled", "Filled"

    title = models.CharField(max_length=120)
    department = models.ForeignKey("Department", on_delete=models.PROTECT, related_name="job_postings")
    hiring_manager = models.ForeignKey("Employee", on_delete=models.SET_NULL, null=True, blank=True,
                                       related_name="jobs_hiring")
    employment_type = models.CharField(max_length=12, choices=Employment.choices, default=Employment.FULL_TIME)
    location = models.CharField(max_length=120, blank=True)
    description = models.TextField(max_length=8000, blank=True)
    openings = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, editable=False,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta(TenantOwned.Meta):
        ordering = ["-created_at"]
        permissions = [("manage_recruitment", "Can manage job postings and candidates")]

    @property
    def is_live(self):
        return self.status == self.Status.OPEN

    @property
    def hired_count(self):
        return self.applications.filter(stage=Application.Stage.HIRED).count()

    def __str__(self):
        return self.title


class Candidate(TenantOwned):
    class Source(models.TextChoices):
        DIRECT = "direct", "Direct application"
        REFERRAL = "referral", "Employee referral"
        JOB_BOARD = "job_board", "Job board"
        AGENCY = "agency", "Agency"
        LINKEDIN = "linkedin", "LinkedIn"
        OTHER = "other", "Other"

    full_name = models.CharField(max_length=120)
    email = models.EmailField()
    phone = models.CharField(max_length=20, blank=True)
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.DIRECT)
    headline = models.CharField(max_length=150, blank=True, help_text="Current role or short summary.")
    resume = models.FileField(upload_to=resume_path, blank=True,
                              validators=[FileExtensionValidator(["pdf", "doc", "docx", "txt", "rtf"])])
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantOwned.Meta):
        ordering = ["full_name"]

    def clean(self):
        self.email = self.email.strip().lower()

    def __str__(self):
        return self.full_name


class Application(TenantOwned):
    class Stage(models.TextChoices):
        APPLIED = "applied", "Applied"
        SCREENING = "screening", "Screening"
        INTERVIEW = "interview", "Interview"
        OFFER = "offer", "Offer"
        HIRED = "hired", "Hired"
        REJECTED = "rejected", "Rejected"
        WITHDRAWN = "withdrawn", "Withdrawn"

    # The forward pipeline (terminal states live outside it).
    PIPELINE = [Stage.APPLIED, Stage.SCREENING, Stage.INTERVIEW, Stage.OFFER, Stage.HIRED]
    TERMINAL = {Stage.HIRED, Stage.REJECTED, Stage.WITHDRAWN}

    job = models.ForeignKey(JobPosting, on_delete=models.CASCADE, related_name="applications")
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name="applications")
    stage = models.CharField(max_length=10, choices=Stage.choices, default=Stage.APPLIED)
    rating = models.PositiveSmallIntegerField(default=0, validators=[MinValueValidator(0)],
                                              help_text="0–5; 0 means unrated.")
    applied_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    rejection_reason = models.CharField(max_length=300, blank=True)
    hired_employee = models.OneToOneField("Employee", on_delete=models.SET_NULL, null=True, blank=True,
                                          editable=False, related_name="hired_from")
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   editable=False, related_name="+")

    class Meta(TenantOwned.Meta):
        ordering = ["-applied_at"]
        constraints = [models.UniqueConstraint(fields=["job", "candidate"], name="unique_application"),
                       models.CheckConstraint(check=models.Q(rating__lte=5), name="rating_max_5")]

    @property
    def is_open(self):
        return self.stage not in self.TERMINAL

    def clean(self):
        if self.rating > 5:
            raise ValidationError({"rating": "Rating is out of 5."})

    def __str__(self):
        return f"{self.candidate} → {self.job}"


class Interview(TenantOwned):
    class Mode(models.TextChoices):
        PHONE = "phone", "Phone"
        VIDEO = "video", "Video"
        ONSITE = "onsite", "On-site"

    class Recommendation(models.TextChoices):
        STRONG_YES = "strong_yes", "Strong hire"
        YES = "yes", "Hire"
        NO = "no", "No hire"
        STRONG_NO = "strong_no", "Strong no hire"

    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="interviews")
    round_name = models.CharField(max_length=80, default="Interview")
    scheduled_for = models.DateTimeField()
    mode = models.CharField(max_length=8, choices=Mode.choices, default=Mode.VIDEO)
    interviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="interviews")
    completed = models.BooleanField(default=False)
    recommendation = models.CharField(max_length=10, choices=Recommendation.choices, blank=True)
    feedback = models.TextField(max_length=4000, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, editable=False,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantOwned.Meta):
        ordering = ["scheduled_for"]

    def __str__(self):
        return f"{self.round_name} · {self.application.candidate}"


class ApplicationNote(TenantOwned):
    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="notes")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, editable=False,
                               related_name="+")
    text = models.CharField(max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantOwned.Meta):
        ordering = ["-created_at"]

    def __str__(self):
        return self.text[:40]
