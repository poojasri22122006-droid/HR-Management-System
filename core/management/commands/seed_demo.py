"""Fictional sample records for a local demo. Safe to run again."""
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from core import tenancy
from core.models import (
    Announcement,
    Application,
    Attendance,
    Candidate,
    ChecklistTemplate,
    ChecklistTemplateItem,
    Department,
    Employee,
    Goal,
    Interview,
    JobPosting,
    LeaveRequest,
    Membership,
    Organization,
    PayComponent,
    Payroll,
    PayrollProfile,
    Review,
    ReviewCycle,
    SalaryComponent,
    working_dates,
)
from core.services_hr import assign_checklist
from core.services_payroll import finalize_payroll

DEPARTMENTS = [
    ("Engineering", "Software development and technology"),
    ("Human Resources", "People operations and recruitment"),
    ("Finance", "Accounting and financial operations"),
    ("Operations", "Business operations and support"),
]
EMPLOYEES = [
    ("EMP001", "Ananya", "Rao", "Engineering", "Engineering Manager", 45000, None),
    ("EMP002", "Arjun", "Mehta", "Engineering", "UI Developer", 42000, "EMP001"),
    ("EMP003", "Meera", "Iyer", "Human Resources", "HR Executive", 38000, None),
    ("EMP004", "Vikram", "Shah", "Finance", "Accountant", 40000, None),
    ("EMP005", "Nila", "Kumar", "Operations", "Operations Associate", 32000, None),
    ("EMP006", "Kiran", "Das", "Engineering", "QA Analyst", 35000, "EMP001"),
]
LEAVES = [
    ("EMP002", "pending", "casual", 3, "Personal appointment"),
    ("EMP003", "approved", "annual", 5, "Planned holiday"),
    ("EMP005", "pending", "casual", 7, "Family event"),
]


class Command(BaseCommand):
    help = "Add fictional departments, employees, attendance, leave and payroll examples."

    @transaction.atomic
    def handle(self, *args, **options):
        today = timezone.localdate()
        org, _ = Organization.objects.get_or_create(
            slug="demo", defaults={"name": "PeopleHub Demo", "country": "IN", "currency": "INR"})
        tenancy.set_current_organization(org)
        departments = {name: Department.objects.get_or_create(name=name, defaults={"description": text})[0]
                       for name, text in DEPARTMENTS}
        people = {}
        for i, (code, first, last, department, role, salary, manager) in enumerate(EMPLOYEES):
            person, _ = Employee.objects.get_or_create(employee_id=code, defaults={
                "first_name": first, "last_name": last, "email": f"{first}.{last}@example.com".lower(),
                "department": departments[department], "designation": role, "manager": people.get(manager),
                "joined_on": today - timedelta(days=140 - i * 17), "monthly_salary": Decimal(salary)})
            people[code] = person
            on_leave = person.leaves.filter(status="approved", start_date__lte=today, end_date__gte=today).exists()
            Attendance.objects.get_or_create(employee=person, date=today, defaults={
                "status": "leave" if on_leave else "present" if i < 5 else "absent", "remarks": "Demo record"})
            # Statutory profile: Karnataka PT for all; put the manager on the old
            # regime so the demo payslip shows TDS.
            profile = PayrollProfile.objects.get_or_create(employee=person)[0]
            profile.pt_state = "KA"
            profile.tax_regime = "old" if code == "EMP001" else "new"
            profile.pan = f"ABCDE{1000 + i}F"
            profile.uan = f"1000{i:08d}"
            profile.save()
            # Seed the current month plus the previous three, so the statutory
            # register, challans and Form 16 have a few months of history.
            joined_month = person.joined_on.replace(day=1)
            for back in range(4):
                m = today.replace(day=1)
                for _ in range(back):
                    m = (m - timedelta(days=1)).replace(day=1)
                if m < joined_month:
                    continue
                payroll, made = Payroll.objects.get_or_create(
                    employee=person, month=m, defaults={
                        "basic_salary": person.monthly_salary, "allowances": Decimal(2000),
                        "deductions": Decimal(500),
                        "paid": back > 0 or i < 4,
                        "paid_at": timezone.now() if (back > 0 or i < 4) else None})
                if made:
                    finalize_payroll(payroll)  # compute PF/ESI/PT/TDS
        for code, status, leave_type, offset, reason in LEAVES:
            if people[code].leaves.exists():
                continue
            start, end = working_dates(today + timedelta(days=offset), today + timedelta(days=offset + 30))[:2]
            LeaveRequest.objects.create(employee=people[code], start_date=start, end_date=end, status=status,
                                        leave_type=leave_type, reason=reason)

        # Pay components and per-employee salary structure.
        components = {
            "House Rent Allowance": ("earning", True),
            "Transport Allowance": ("earning", False),
            "Provident Fund": ("deduction", False),
            "Professional Tax": ("deduction", False),
        }
        catalog = {name: PayComponent.objects.get_or_create(
            name=name, defaults={"kind": kind, "taxable": taxable})[0] for name, (kind, taxable) in components.items()}
        for person in people.values():
            structure = {
                "House Rent Allowance": person.monthly_salary * Decimal("0.20"),
                "Transport Allowance": Decimal(1600),
                "Provident Fund": person.monthly_salary * Decimal("0.12"),
                "Professional Tax": Decimal(200),
            }
            for name, amount in structure.items():
                SalaryComponent.objects.get_or_create(
                    employee=person, component=catalog[name], defaults={"amount": amount.quantize(Decimal("0.01"))})

        # Announcements.
        Announcement.objects.get_or_create(title="Welcome to PeopleHub", defaults={
            "body": "Our new HR platform is live. Update your profile, check your leave balance and download payslips.",
            "pinned": True})
        Announcement.objects.get_or_create(title="Year-end holiday schedule", defaults={
            "body": "The office will be closed for the year-end break. Apply for any planned leave early."})

        # Onboarding checklist template + one assignment.
        tmpl, created = ChecklistTemplate.objects.get_or_create(name="Standard onboarding", stage="onboarding")
        if created:
            for order, text in enumerate([
                "Sign and return employment contract", "Collect ID and bank details",
                "Create email and system accounts", "Assign workstation and equipment",
                "Introduce to team and manager", "Enrol in payroll"]):
                ChecklistTemplateItem.objects.create(template=tmpl, text=text, order=order)
        newest = min(people.values(), key=lambda e: e.joined_on)
        if not newest.checklists.exists():
            cl = assign_checklist(newest, tmpl)
            for item in cl.items.all()[:2]:
                item.done = True
                item.done_at = timezone.now()
                item.save()

        # --- Recruiting: a couple of open roles with candidates across the pipeline ---
        eng = departments["Engineering"]
        manager = people.get("EMP001")
        job1, _ = JobPosting.objects.get_or_create(title="Backend Engineer", department=eng, defaults={
            "hiring_manager": manager, "employment_type": "full_time", "location": "Remote",
            "openings": 2, "status": "open",
            "description": "Build and scale our services. Python, Django and SQL experience preferred."})
        job2, _ = JobPosting.objects.get_or_create(title="HR Business Partner", department=departments["Human Resources"],
            defaults={"employment_type": "full_time", "location": "Chennai", "openings": 1, "status": "open",
                      "description": "Partner with leaders on people strategy, hiring and employee relations."})
        pipeline = [
            (job1, "Rhea Kapoor", "rhea.kapoor@example.com", "Senior Backend Engineer", "applied", 0),
            (job1, "Sanjay Verma", "sanjay.verma@example.com", "Backend Engineer @ FinCo", "screening", 3),
            (job1, "Divya Nair", "divya.nair@example.com", "Platform Engineer", "interview", 4),
            (job1, "Imran Qureshi", "imran.qureshi@example.com", "Full-stack Developer", "offer", 5),
            (job2, "Leela Menon", "leela.menon@example.com", "HR Generalist", "screening", 4),
            (job2, "Farah Khan", "farah.khan@example.com", "People Ops Lead", "interview", 3),
        ]
        for job, name, email, headline, stage, rating in pipeline:
            if Application.objects.filter(job=job, candidate__email=email).exists():
                continue
            cand = Candidate.objects.create(full_name=name, email=email, headline=headline,
                                            source="job_board")
            app = Application.objects.create(job=job, candidate=cand, stage=stage, rating=rating)
            if stage in ("interview", "offer"):
                Interview.objects.create(application=app, round_name="Technical screen", mode="video",
                    scheduled_for=timezone.now() - timedelta(days=2), completed=True,
                    recommendation="yes" if stage == "offer" else "strong_yes",
                    feedback="Solid fundamentals and clear communication.")

        # --- Performance: an active review cycle with goals and some submitted reviews ---
        cycle, _ = ReviewCycle.objects.get_or_create(name="H2 2026 Review", defaults={
            "period_start": date(today.year, 7, 1), "period_end": date(today.year, 12, 31),
            "status": "active", "launched_at": timezone.now()})
        goal_specs = [
            ("EMP002", "Ship the payroll redesign", "Release v2 of payroll to all users", 80, "in_progress"),
            ("EMP002", "Mentor two junior engineers", "Weekly 1:1s and growth plans", 50, "in_progress"),
            ("EMP003", "Reduce time-to-hire by 20%", "Measured across all open roles", 40, "in_progress"),
        ]
        for code, title, desc, pct, st in goal_specs:
            emp = people.get(code)
            if emp and not Goal.objects.filter(employee=emp, title=title).exists():
                Goal.objects.create(employee=emp, cycle=cycle, title=title, description=desc,
                                    progress=pct, status=st, weight=3)
        # Create the review rows for active employees (self + manager), mirroring launch.
        for emp in Employee.objects.filter(status=Employee.Status.ACTIVE):
            self_r, _ = Review.objects.get_or_create(cycle=cycle, employee=emp, kind="self",
                                                     defaults={"reviewer": emp})
            if emp.manager_id:
                Review.objects.get_or_create(cycle=cycle, employee=emp, kind="manager",
                                             defaults={"reviewer": emp.manager})
        # Fill in one completed pair so screens show real content.
        sample = people.get("EMP002")
        if sample:
            sr = Review.objects.filter(cycle=cycle, employee=sample, kind="self").first()
            if sr and sr.status == "pending":
                sr.overall_rating = 4
                sr.strengths = "Delivered the payroll redesign on schedule and unblocked the team several times."
                sr.improvements = "Would like to delegate more and document design decisions earlier."
                sr.status = "submitted"; sr.submitted_at = timezone.now(); sr.save()
            mr = Review.objects.filter(cycle=cycle, employee=sample, kind="manager").first()
            if mr and mr.status == "pending":
                mr.overall_rating = 4
                mr.strengths = "Strong ownership and technical judgement; a dependable senior presence."
                mr.improvements = "Grow the mentoring habit into a repeatable onboarding playbook."
                mr.comments = "A clear 'exceeds' this cycle. Ready for more scope next half."
                mr.status = "submitted"; mr.submitted_at = timezone.now(); mr.save()

        # Attach every existing account to the demo workspace so logins are scoped.
        for user in get_user_model().objects.filter(is_active=True):
            Membership.objects.get_or_create(user=user, defaults={"organization": org})

        self.stdout.write(self.style.SUCCESS("Fictional demo records are ready. Use your existing login account."))
