"""Tests for the product modules: pay components, documents, announcements,
checklists, attendance regularization, notifications, reports, API, leave rules."""
from datetime import timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse

from ..models import (
    Announcement,
    Attendance,
    AttendanceRegularization,
    ChecklistTemplate,
    ChecklistTemplateItem,
    EmployeeDocument,
    Notification,
    PayComponent,
    SalaryComponent,
)
from ..services import leave_balance
from ..services_hr import assign_checklist, snapshot_components
from .base import HRTestCase


class LeaveRulesTests(HRTestCase):
    def test_half_day_counts_as_half(self):
        self.login(self.worker.user)
        self.post("apply_leave", leave_type="casual", start_date=self.monday, end_date=self.monday,
                  half_day="on", reason="Half day")
        bal = leave_balance(self.worker, "casual", self.monday.year)
        self.assertEqual(bal["used"], Decimal("0.5"))

    def test_half_day_rejected_for_multi_day(self):
        self.login(self.worker.user)
        r = self.post("apply_leave", leave_type="casual", start_date=self.monday,
                      end_date=self.monday + timedelta(days=1), half_day="on", reason="x", expect=200)
        self.assertTrue(r.context["form"].errors)

    @override_settings(LEAVE_CARRY_FORWARD={"casual": 0, "sick": 0, "annual": 6})
    def test_carry_forward_is_capped_and_terminates(self):
        # No infinite recursion, and carry is capped at the configured maximum.
        bal = leave_balance(self.worker, "annual", self.today.year)
        self.assertIsNotNone(bal["available"])
        self.assertLessEqual(bal["carried"], Decimal(6))


class PayComponentTests(HRTestCase):
    def test_payslip_includes_components_and_pdf(self):
        pay = self.payroll(allowances=Decimal(2000), deductions=Decimal(500))
        hra = PayComponent.objects.create(name="HRA", kind="earning")
        pf = PayComponent.objects.create(name="PF", kind="deduction")
        SalaryComponent.objects.create(employee=self.worker, component=hra, amount=Decimal(1000))
        SalaryComponent.objects.create(employee=self.worker, component=pf, amount=Decimal(300))
        snapshot_components(pay)
        self.assertEqual(pay.gross_salary, Decimal(13000))      # 10000 + 2000 + 1000
        self.assertEqual(pay.total_deductions, Decimal(800))    # 500 + 300
        self.assertEqual(pay.net_salary, Decimal(12200))
        self.login(self.hr)
        html = self.client.get(reverse("payslip", args=[pay.pk]))
        self.assertContains(html, "HRA")
        pdf = self.client.get(reverse("payslip_pdf", args=[pay.pk]))
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf["Content-Type"], "application/pdf")


class DocumentTests(HRTestCase):
    def _upload(self, visible=True):
        return EmployeeDocument.objects.create(
            employee=self.worker, title="Contract", category="contract", visible_to_employee=visible,
            file=SimpleUploadedFile("c.txt", b"hello"))

    def test_employee_sees_only_visible_documents(self):
        hidden = self._upload(visible=False)
        self.login(self.worker.user)
        self.assertEqual(self.client.get(reverse("download_document", args=[hidden.pk])).status_code, 403)

    def test_other_employee_cannot_download(self):
        doc = self._upload()
        self.login(self.other.user)
        self.assertEqual(self.client.get(reverse("download_document", args=[doc.pk])).status_code, 403)

    def test_hr_can_download(self):
        doc = self._upload()
        self.login(self.hr)
        self.assertEqual(self.client.get(reverse("download_document", args=[doc.pk])).status_code, 200)

    def test_cannot_upload_to_own_profile(self):
        officer = self.account("doc-officer", "HR Officer")
        me = self.person("E9", officer)
        self.login(officer)
        self.assertEqual(self.client.get(reverse("upload_document", args=[me.pk])).status_code, 403)


class AnnouncementTests(HRTestCase):
    def test_posting_notifies_active_employees(self):
        self.login(self.hr)
        self.add("announcements", {"title": "Hello", "body": "Welcome aboard", "starts_on": self.today})
        self.assertTrue(Announcement.objects.filter(title="Hello").exists())
        self.assertTrue(Notification.objects.filter(recipient=self.worker.user).exists())

    def test_expired_announcement_is_hidden(self):
        Announcement.objects.create(title="Old", body="x", starts_on=self.today - timedelta(days=10),
                                    expires_on=self.today - timedelta(days=1))
        self.login(self.worker.user)
        self.assertNotContains(self.client.get(reverse("announcements")), "Old")


class ChecklistTests(HRTestCase):
    def setUp(self):
        super().setUp()
        self.tmpl = ChecklistTemplate.objects.create(name="Onboarding", stage="onboarding")
        for i, t in enumerate(["Contract", "Laptop", "Email"]):
            ChecklistTemplateItem.objects.create(template=self.tmpl, text=t, order=i)

    def test_assign_and_progress(self):
        cl = assign_checklist(self.worker, self.tmpl)
        self.assertEqual(cl.progress["total"], 3)
        self.assertEqual(cl.progress["percent"], 0)
        self.login(self.hr)
        item = cl.items.first()
        self.post("toggle_checklist", item.pk)
        item.refresh_from_db()
        self.assertTrue(item.done)
        self.assertIsNotNone(item.done_at)


class RegularizationTests(HRTestCase):
    def test_submit_and_approve_creates_attendance(self):
        past = self.today - timedelta(days=2)
        if past.weekday() >= 5:
            past -= timedelta(days=2)
        self.login(self.worker.user)
        self.post("request_regularization", requested_status="present", date=past,
                  check_in="09:00", reason="Forgot to check in")
        reg = AttendanceRegularization.objects.get(employee=self.worker)
        self.assertEqual(reg.status, "pending")
        self.login(self.boss.user)  # manager may decide
        self.post("decide_regularization", reg.pk, "approved")
        reg.refresh_from_db()
        self.assertEqual(reg.status, "approved")
        self.assertTrue(Attendance.objects.filter(employee=self.worker, date=past, status="present").exists())

    def test_cannot_decide_own_request(self):
        past = self.today - timedelta(days=3)
        reg = AttendanceRegularization.objects.create(employee=self.worker, date=past,
                                                      requested_status="present", reason="x")
        self.login(self.worker.user)
        self.assertEqual(self.client.post(reverse("decide_regularization", args=[reg.pk, "approved"])).status_code, 403)


class ReportsAndNavTests(HRTestCase):
    def test_reports_page_renders(self):
        self.payroll()
        self.login(self.hr)
        self.assertEqual(self.client.get(reverse("reports")).status_code, 200)

    def test_reports_forbidden_for_employee(self):
        self.login(self.worker.user)
        self.assertEqual(self.client.get(reverse("reports")).status_code, 403)

    def test_directory_open_to_all(self):
        self.login(self.worker.user)
        self.assertContains(self.client.get(reverse("directory")), self.boss.full_name)

    def test_org_chart_renders(self):
        self.login(self.hr)
        self.assertEqual(self.client.get(reverse("org_chart")).status_code, 200)


class ApiTests(HRTestCase):
    def test_token_required(self):
        self.assertEqual(self.client.get("/api/employees/").status_code, 401)

    def test_employee_scoped_to_self(self):
        self.payroll()
        token = self.client.post(reverse("api-token"),
                                 {"username": "worker", "password": "demo-test-strong-123"}).json()["token"]
        res = self.client.get("/api/payroll/", HTTP_AUTHORIZATION=f"Token {token}")
        self.assertEqual(res.json()["count"], 1)

    def test_hr_sees_all(self):
        self.payroll(); self.payroll(self.other)
        token = self.client.post(reverse("api-token"),
                                 {"username": "hr", "password": "demo-test-strong-123"}).json()["token"]
        res = self.client.get("/api/payroll/", HTTP_AUTHORIZATION=f"Token {token}")
        self.assertEqual(res.json()["count"], 2)
