"""Applicant tracking views: jobs, a candidate pipeline board, application
detail with interviews/feedback/notes, and the hire-to-employee flow."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .. import audit
from ..forms import ApplicationCreateForm, FeedbackForm, HireForm, InterviewForm, JobPostingForm, NoteForm
from ..models import Application, Candidate, Interview, JobPosting
from ..policies import (
    can_edit_application,
    can_give_feedback,
    can_manage_recruitment,
    can_view_application,
    can_view_job,
    is_hiring_manager,
    profile_for,
)
from ..services_ats import add_note, hire_application, move_stage, rate_application, schedule_interview, submit_feedback


def _jobs_for(user):
    """Jobs a user may see: recruiters see all; a manager sees jobs they own."""
    qs = JobPosting.objects.select_related("department", "hiring_manager").annotate(
        candidate_count=Count("applications"))
    if can_manage_recruitment(user) or user.has_perm("core.view_jobposting"):
        return qs
    profile = profile_for(user)
    return qs.filter(hiring_manager=profile) if profile else qs.none()


@login_required
def jobs(request):
    if not (can_manage_recruitment(request.user) or request.user.has_perm("core.view_jobposting")
            or _jobs_for(request.user).exists()):
        raise PermissionDenied
    status = request.GET.get("status", "")
    jobs = _jobs_for(request.user)
    if status in JobPosting.Status.values:
        jobs = jobs.filter(status=status)
    return render(request, "core/ats/jobs.html", {
        "section": "jobs", "jobs": jobs, "status": status,
        "statuses": JobPosting.Status.choices, "can_manage": can_manage_recruitment(request.user),
        "open_count": _jobs_for(request.user).filter(status="open").count(),
    })


@login_required
def job_form(request, pk=None):
    if not can_manage_recruitment(request.user):
        raise PermissionDenied
    job = get_object_or_404(JobPosting, pk=pk) if pk else None
    form = JobPostingForm(request.POST or None, instance=job)
    if request.method == "POST" and form.is_valid():
        if job is None:
            form.instance.created_by = request.user
        job = form.save()
        messages.success(request, f"Job {'updated' if pk else 'created'}.")
        return redirect("job_detail", pk=job.pk)
    return render(request, "core/form.html", {"form": form, "section": "jobs",
                  "title": ("Edit job" if pk else "New job posting"),
                  "cancel_url": reverse("job_detail", args=[pk]) if pk else reverse("jobs")})


@login_required
def job_detail(request, pk):
    job = get_object_or_404(JobPosting.objects.select_related("department", "hiring_manager"), pk=pk)
    if not can_view_job(request.user, job):
        raise PermissionDenied
    apps = job.applications.select_related("candidate").prefetch_related("interviews")
    board = [{"stage": value, "label": label,
              "apps": [a for a in apps if a.stage == value]}
             for value, label in Application.Stage.choices]
    return render(request, "core/ats/job_detail.html", {
        "section": "jobs", "job": job, "board": board,
        "can_edit": can_manage_recruitment(request.user) or is_hiring_manager(request.user, job),
        "can_manage": can_manage_recruitment(request.user),
        "stages": Application.Stage.choices,
    })


@require_POST
@login_required
def job_close(request, pk):
    if not can_manage_recruitment(request.user):
        raise PermissionDenied
    job = get_object_or_404(JobPosting, pk=pk)
    job.status = JobPosting.Status.CLOSED
    job.closed_at = timezone.now()
    job.save()
    messages.success(request, "Job closed.")
    return redirect("job_detail", pk=pk)


@login_required
def add_candidate(request, pk):
    job = get_object_or_404(JobPosting, pk=pk)
    if not can_manage_recruitment(request.user):
        raise PermissionDenied
    form = ApplicationCreateForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        candidate = Candidate.objects.create(
            full_name=data["full_name"], email=data["email"], phone=data["phone"],
            headline=data["headline"], source=data["source"], resume=data.get("resume") or "")
        if Application.objects.filter(job=job, candidate__email=data["email"]).exists():
            messages.error(request, "That candidate is already in this job's pipeline.")
            return redirect("job_detail", pk=pk)
        app = Application.objects.create(job=job, candidate=candidate)
        audit.record("created", app)
        messages.success(request, f"{candidate.full_name} added to the pipeline.")
        return redirect("application_detail", pk=app.pk)
    return render(request, "core/form.html", {"form": form, "section": "jobs", "multipart": True,
                  "title": f"Add candidate · {job.title}", "cancel_url": reverse("job_detail", args=[pk])})


@login_required
def application_detail(request, pk):
    app = get_object_or_404(Application.objects.select_related("job__hiring_manager", "candidate", "hired_employee"),
                            pk=pk)
    if not can_view_application(request.user, app):
        raise PermissionDenied
    return render(request, "core/ats/application.html", {
        "section": "jobs", "app": app,
        "interviews": app.interviews.select_related("interviewer"),
        "notes": app.notes.select_related("author"),
        "note_form": NoteForm(), "interview_form": InterviewForm(),
        "stages": Application.Stage.choices, "pipeline": Application.PIPELINE,
        "can_edit": can_edit_application(request.user, app),
        "can_manage": can_manage_recruitment(request.user),
        "ratings": range(1, 6),
    })


@require_POST
@login_required
def move_application(request, pk):
    app = get_object_or_404(Application, pk=pk)
    try:
        move_stage(request.user, app, request.POST.get("stage", ""), request.POST.get("reason", ""))
    except (ValidationError, PermissionDenied) as e:
        messages.error(request, getattr(e, "messages", ["Not allowed."])[0] if isinstance(e, ValidationError) else "Not allowed.")
    else:
        messages.success(request, "Pipeline updated.")
    return redirect("application_detail", pk=pk)


@require_POST
@login_required
def rate_application_view(request, pk):
    app = get_object_or_404(Application, pk=pk)
    try:
        rate_application(request.user, app, int(request.POST.get("rating", 0)))
    except (ValueError, ValidationError, PermissionDenied):
        messages.error(request, "Could not save rating.")
    return redirect("application_detail", pk=pk)


@require_POST
@login_required
def add_note_view(request, pk):
    app = get_object_or_404(Application, pk=pk)
    if not can_view_application(request.user, app):
        raise PermissionDenied
    form = NoteForm(request.POST)
    if form.is_valid():
        add_note(request.user, app, form.cleaned_data["text"])
    return redirect("application_detail", pk=pk)


@login_required
def schedule_interview_view(request, pk):
    app = get_object_or_404(Application.objects.select_related("job"), pk=pk)
    if not can_edit_application(request.user, app):
        raise PermissionDenied
    form = InterviewForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.instance.application = app
        try:
            schedule_interview(request.user, form.instance)
        except ValidationError as e:
            form.add_error(None, e)
        else:
            messages.success(request, "Interview scheduled.")
            return redirect("application_detail", pk=pk)
    return render(request, "core/form.html", {"form": form, "section": "jobs",
                  "title": f"Schedule interview · {app.candidate.full_name}",
                  "cancel_url": reverse("application_detail", args=[pk])})


@login_required
def feedback_view(request, pk):
    interview = get_object_or_404(Interview.objects.select_related("application__job"), pk=pk)
    if not can_give_feedback(request.user, interview):
        raise PermissionDenied
    form = FeedbackForm(request.POST or None, instance=interview)
    if request.method == "POST" and form.is_valid():
        submit_feedback(request.user, interview, form.cleaned_data["recommendation"], form.cleaned_data["feedback"])
        messages.success(request, "Feedback submitted.")
        return redirect("application_detail", pk=interview.application_id)
    return render(request, "core/form.html", {"form": form, "section": "jobs",
                  "title": f"Interview feedback · {interview.application.candidate.full_name}",
                  "cancel_url": reverse("application_detail", args=[interview.application_id])})


@login_required
def hire_view(request, pk):
    app = get_object_or_404(Application.objects.select_related("job__department", "candidate"), pk=pk)
    if not can_edit_application(request.user, app):
        raise PermissionDenied
    if app.stage in {Application.Stage.HIRED, Application.Stage.REJECTED, Application.Stage.WITHDRAWN}:
        messages.error(request, "This application is already closed.")
        return redirect("application_detail", pk=pk)
    names = app.candidate.full_name.split(" ", 1)
    initial = {"first_name": names[0], "last_name": names[1] if len(names) > 1 else "",
               "email": app.candidate.email, "phone": app.candidate.phone,
               "department": app.job.department_id, "designation": app.job.title,
               "manager": app.job.hiring_manager_id, "joined_on": timezone.localdate()}
    form = HireForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            hire_application(request.user, app, form.instance)
        except ValidationError as e:
            for field, errs in getattr(e, "message_dict", {"__all__": e.messages}).items():
                form.add_error(field if field in form.fields else None, errs)
        else:
            messages.success(request, f"{app.candidate.full_name} hired as {form.instance.employee_id}. "
                                      "Onboarding has started.")
            return redirect("employee_detail", pk=form.instance.pk)
    return render(request, "core/ats/hire.html", {"form": form, "section": "jobs", "app": app,
                  "title": f"Hire {app.candidate.full_name}",
                  "cancel_url": reverse("application_detail", args=[pk])})
