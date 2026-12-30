"""Hiring operations: stage transitions, interviews, feedback and converting a
hired candidate into an employee. Transactional; emit audit and notifications."""
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from . import audit
from .models import Application, Interview, JobPosting
from .policies import can_edit_application
from .services_hr import assign_checklist, notify_user


def _notify_recruiters(text, url, exclude=None):
    User = get_user_model()
    for user in User.objects.filter(is_active=True, groups__permissions__codename="manage_recruitment").distinct():
        if user.pk != getattr(exclude, "pk", None):
            notify_user(user, text, url)


@transaction.atomic
def move_stage(user, application, stage, reason=""):
    application = Application.objects.select_for_update().select_related("job__hiring_manager").get(pk=application.pk)
    if not can_edit_application(user, application):
        raise PermissionDenied
    if stage not in Application.Stage.values:
        raise ValidationError("Unknown stage.")
    if application.stage == Application.Stage.HIRED:
        raise ValidationError("A hired application cannot be moved. ")
    if stage == Application.Stage.HIRED:
        raise ValidationError("Use the hire action to record a hire.")
    application.stage = stage
    application.rejection_reason = reason if stage == Application.Stage.REJECTED else ""
    if stage in Application.TERMINAL:
        application.decided_by = user
    application.full_clean()
    application.save()
    audit.record("stage_changed", application, changes={"stage": ["", stage]})
    # Keep the hiring manager informed of their pipeline.
    if application.job.hiring_manager and application.job.hiring_manager.user_id:
        notify_user(application.job.hiring_manager.user,
                    f"{application.candidate.full_name} moved to {application.get_stage_display()} for {application.job.title}",
                    reverse("application_detail", args=[application.pk]))
    return application


@transaction.atomic
def rate_application(user, application, rating):
    application = Application.objects.select_for_update().get(pk=application.pk)
    if not can_edit_application(user, application):
        raise PermissionDenied
    application.rating = rating
    application.full_clean()
    application.save()
    return application


@transaction.atomic
def schedule_interview(user, interview):
    interview.created_by = user
    interview.full_clean()
    interview.save()
    if interview.interviewer_id and interview.interviewer_id != user.pk:
        notify_user(interview.interviewer,
                    f"You're interviewing {interview.application.candidate.full_name} "
                    f"({interview.round_name}) on {timezone.localtime(interview.scheduled_for):%d %b, %H:%M}",
                    reverse("application_detail", args=[interview.application_id]))
    audit.record("created", interview)
    return interview


@transaction.atomic
def submit_feedback(user, interview, recommendation, feedback):
    interview = Interview.objects.select_for_update().select_related("application__job").get(pk=interview.pk)
    from .policies import can_give_feedback
    if not can_give_feedback(user, interview):
        raise PermissionDenied
    interview.recommendation = recommendation
    interview.feedback = feedback
    interview.completed = True
    interview.full_clean()
    interview.save()
    _notify_recruiters(
        f"Interview feedback in for {interview.application.candidate.full_name} ({interview.application.job.title})",
        reverse("application_detail", args=[interview.application_id]), exclude=user)
    return interview


@transaction.atomic
def add_note(user, application, text):
    note = application.notes.create(author=user, text=text)
    return note


@transaction.atomic
def hire_application(user, application, employee):
    """Convert a hired candidate into an Employee and close the loop into HR."""
    application = Application.objects.select_for_update().select_related("job").get(pk=application.pk)
    if not can_edit_application(user, application):
        raise PermissionDenied
    if application.stage == Application.Stage.HIRED:
        raise ValidationError("This candidate has already been hired.")
    if application.stage in {Application.Stage.REJECTED, Application.Stage.WITHDRAWN}:
        raise ValidationError("This application is closed.")
    employee.full_clean()
    employee.save()
    application.hired_employee = employee
    application.stage = Application.Stage.HIRED
    application.decided_by = user
    application.save()
    audit.record("hired", application, changes={"employee": ["", employee.employee_id]})
    # Mark the job filled once every opening is taken.
    job = JobPosting.objects.select_for_update().get(pk=application.job_id)
    if job.hired_count >= job.openings:
        job.status = JobPosting.Status.FILLED
        job.closed_at = timezone.now()
        job.save()
    # Start onboarding automatically if a standard template exists.
    from .models import ChecklistTemplate
    template = ChecklistTemplate.objects.filter(stage="onboarding", active=True).first()
    if template:
        assign_checklist(employee, template)
    _notify_recruiters(f"{application.candidate.full_name} was hired for {job.title}",
                       reverse("job_detail", args=[job.pk]), exclude=user)
    return employee
