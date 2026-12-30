"""Applicant tracking: pipeline moves, interviews/feedback, access scoping, and
the hire → employee flow."""
from datetime import date
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from ..models import Application, Candidate, ChecklistTemplate, Employee, Interview, JobPosting
from ..roles import RECRUITER
from ..services_ats import hire_application, move_stage, submit_feedback
from .base import HRTestCase


class AtsBase(HRTestCase):
    def setUp(self):
        super().setUp()
        self.recruiter = self.account("recruiter", RECRUITER)
        self.job = JobPosting.objects.create(title="Backend Engineer", department=self.dept,
                                             hiring_manager=self.boss, status="open", openings=1)
        self.cand = Candidate.objects.create(full_name="Rhea Kapoor", email="rhea@example.com")
        self.app = Application.objects.create(job=self.job, candidate=self.cand, stage="interview")


class PipelineTests(AtsBase):
    def test_recruiter_moves_stage(self):
        move_stage(self.recruiter, self.app, "offer")
        self.app.refresh_from_db()
        self.assertEqual(self.app.stage, "offer")

    def test_cannot_jump_to_hired_via_move(self):
        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            move_stage(self.recruiter, self.app, "hired")

    def test_reject_records_reason_and_decider(self):
        move_stage(self.recruiter, self.app, "rejected", reason="Not a fit")
        self.app.refresh_from_db()
        self.assertEqual(self.app.stage, "rejected")
        self.assertEqual(self.app.rejection_reason, "Not a fit")
        self.assertEqual(self.app.decided_by, self.recruiter)

    def test_duplicate_application_blocked(self):
        from django.db import IntegrityError, transaction
        with self.assertRaises(IntegrityError), transaction.atomic():
            Application.objects.create(job=self.job, candidate=self.cand)


class AccessTests(AtsBase):
    def test_outsider_cannot_view_application(self):
        self.login(self.worker.user)
        self.assertEqual(self.client.get(reverse("application_detail", args=[self.app.pk])).status_code, 403)

    def test_hiring_manager_sees_own_job_pipeline(self):
        # boss is the hiring manager and has no recruiter role
        self.login(self.boss.user)
        self.assertEqual(self.client.get(reverse("job_detail", args=[self.job.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("application_detail", args=[self.app.pk])).status_code, 200)

    def test_hiring_manager_cannot_create_jobs(self):
        self.login(self.boss.user)
        self.assertEqual(self.client.get(reverse("job_create")).status_code, 403)


class InterviewTests(AtsBase):
    def test_feedback_marks_completed(self):
        iv = Interview.objects.create(application=self.app, scheduled_for=timezone.now(),
                                      interviewer=self.recruiter)
        submit_feedback(self.recruiter, iv, "yes", "Strong candidate.")
        iv.refresh_from_db()
        self.assertTrue(iv.completed)
        self.assertEqual(iv.recommendation, "yes")

    def test_interviewer_can_give_feedback_without_recruiter_role(self):
        iv = Interview.objects.create(application=self.app, scheduled_for=timezone.now(),
                                      interviewer=self.worker.user)
        submit_feedback(self.worker.user, iv, "no", "Not ready.")
        iv.refresh_from_db()
        self.assertTrue(iv.completed)


class HireTests(AtsBase):
    def test_hire_creates_employee_and_closes_job(self):
        ChecklistTemplate.objects.create(name="Standard onboarding", stage="onboarding")
        emp = Employee(employee_id="EMP100", first_name="Rhea", last_name="Kapoor",
                       email="rhea@example.com", department=self.dept, designation="Backend Engineer",
                       joined_on=date.today(), monthly_salary=Decimal(50000))
        hire_application(self.recruiter, self.app, emp)
        self.app.refresh_from_db()
        self.job.refresh_from_db()
        self.assertEqual(self.app.stage, "hired")
        self.assertEqual(self.app.hired_employee, emp)
        self.assertEqual(self.job.status, "filled")        # single opening filled
        self.assertTrue(emp.checklists.exists())            # onboarding started

    def test_cannot_hire_twice(self):
        from django.core.exceptions import ValidationError
        emp = Employee.objects.create(employee_id="EMP101", first_name="A", last_name="B",
                                      email="a@example.com", department=self.dept, designation="x",
                                      joined_on=date.today(), monthly_salary=Decimal(1))
        self.app.hired_employee = emp
        self.app.stage = "hired"
        self.app.save()
        with self.assertRaises(ValidationError):
            hire_application(self.recruiter, self.app, Employee(
                employee_id="EMP102", first_name="C", last_name="D", email="c@example.com",
                department=self.dept, designation="x", joined_on=date.today(), monthly_salary=Decimal(1)))

    def test_add_candidate_endpoint(self):
        self.login(self.recruiter)
        r = self.client.post(reverse("add_candidate", args=[self.job.pk]),
                             {"full_name": "New Person", "email": "new@example.com", "source": "direct"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Application.objects.filter(candidate__email="new@example.com").exists())
