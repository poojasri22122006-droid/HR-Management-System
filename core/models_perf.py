"""Performance management: review cycles, goals/OKRs, and self/manager reviews.

Kept in its own module and imported into core.models, so the app label and
migration history are unchanged.
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from .tenancy import TenantOwned


class ReviewCycle(TenantOwned):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ACTIVE = "active", "Active"
        CLOSED = "closed", "Closed"

    name = models.CharField(max_length=120, help_text="e.g. 'H1 2026 Review'.")
    period_start = models.DateField()
    period_end = models.DateField()
    self_review_due = models.DateField(null=True, blank=True)
    manager_review_due = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, editable=False,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    launched_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta(TenantOwned.Meta):
        ordering = ["-period_start"]
        permissions = [("manage_review_cycle", "Can create and launch review cycles")]

    def clean(self):
        if self.period_end and self.period_start and self.period_end < self.period_start:
            raise ValidationError({"period_end": "Period end cannot be before the start."})

    @property
    def is_active(self):
        return self.status == self.Status.ACTIVE

    def __str__(self):
        return self.name


class Goal(TenantOwned):
    class Status(models.TextChoices):
        NOT_STARTED = "not_started", "Not started"
        IN_PROGRESS = "in_progress", "In progress"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    employee = models.ForeignKey("Employee", on_delete=models.CASCADE, related_name="goals")
    cycle = models.ForeignKey(ReviewCycle, on_delete=models.SET_NULL, null=True, blank=True, related_name="goals")
    title = models.CharField(max_length=200)
    description = models.TextField(max_length=2000, blank=True)
    metric = models.CharField(max_length=200, blank=True, help_text="How success is measured.")
    weight = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1), MaxValueValidator(10)],
                                              help_text="Relative importance (1–10).")
    progress = models.PositiveSmallIntegerField(default=0, validators=[MaxValueValidator(100)],
                                               help_text="Percent complete (0–100).")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.NOT_STARTED)
    due_on = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, editable=False,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(TenantOwned.Meta):
        ordering = ["-created_at"]
        constraints = [models.CheckConstraint(check=models.Q(progress__lte=100), name="goal_progress_max_100")]

    def clean(self):
        if self.progress > 100:
            raise ValidationError({"progress": "Progress is a percentage (0–100)."})

    def __str__(self):
        return self.title


class Review(TenantOwned):
    class Kind(models.TextChoices):
        SELF = "self", "Self review"
        MANAGER = "manager", "Manager review"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SUBMITTED = "submitted", "Submitted"
        ACKNOWLEDGED = "acknowledged", "Acknowledged"

    class Rating(models.IntegerChoices):
        UNRATED = 0, "Unrated"
        NEEDS_IMPROVEMENT = 1, "Needs improvement"
        DEVELOPING = 2, "Developing"
        MEETS = 3, "Meets expectations"
        EXCEEDS = 4, "Exceeds expectations"
        OUTSTANDING = 5, "Outstanding"

    cycle = models.ForeignKey(ReviewCycle, on_delete=models.CASCADE, related_name="reviews")
    employee = models.ForeignKey("Employee", on_delete=models.CASCADE, related_name="reviews")
    reviewer = models.ForeignKey("Employee", on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="reviews_given")
    kind = models.CharField(max_length=8, choices=Kind.choices)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    overall_rating = models.PositiveSmallIntegerField(choices=Rating.choices, default=Rating.UNRATED)
    strengths = models.TextField(max_length=4000, blank=True)
    improvements = models.TextField(max_length=4000, blank=True)
    comments = models.TextField(max_length=4000, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True, editable=False)
    acknowledged_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta(TenantOwned.Meta):
        ordering = ["employee__first_name", "kind"]
        constraints = [
            models.UniqueConstraint(fields=["cycle", "employee", "kind"], name="unique_review_per_kind"),
            models.CheckConstraint(check=models.Q(overall_rating__lte=5), name="rating_max_5_review"),
        ]
        permissions = [("view_team_reviews", "Can view reviews for own reports")]

    @property
    def is_editable(self):
        return self.status == self.Status.PENDING

    def __str__(self):
        return f"{self.get_kind_display()} · {self.employee} · {self.cycle}"

    def mark_submitted(self):
        self.status = self.Status.SUBMITTED
        self.submitted_at = timezone.now()
