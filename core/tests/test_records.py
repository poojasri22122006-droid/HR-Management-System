from datetime import date, timedelta
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from ..models import Attendance, Department, Employee, Holiday, LeaveRequest, Payroll
from ..views.records import CONFIG
from .base import HRTestCase


class RecordTests(HRTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.hr)

    def employee_data(self, **extra):
        return {"employee_id": "e9", "first_name": "New", "email": "New@Example.com", "department": self.dept.pk,
                "designation": "Engineer", "joined_on": "2024-01-01", "monthly_salary": "15000", "status": "active", **extra}

    def test_every_page_renders(self):
        self.leave()
        self.payroll()
        Holiday.objects.create(date=self.today, name="Festival")
        Attendance.objects.create(employee=self.worker, date=self.today, status="present")
        self.assertContains(self.client.get(reverse("dashboard")), "Active employees")
        for section in CONFIG:
            self.assertEqual(self.client.get(reverse("records", args=[section])).status_code, 200, section)
            self.assertEqual(self.client.get(reverse("export_records", args=[section])).status_code, 200, section)
            if section != "audit":
                self.assertEqual(self.client.get(reverse("edit_record", args=[section])).status_code, 200, section)
        self.assertEqual(self.client.get(reverse("payroll_run")).status_code, 200)

    def test_unknown_section_and_bad_query(self):
        self.assertEqual(self.client.get("/records/nope/").status_code, 404)
        self.assertEqual(self.client.get("/records/employees/?q=%00&page=zz&status=zz").status_code, 200)

    def test_employee_add_edit_delete_search(self):
        self.add("employees", self.employee_data())
        employee = Employee.objects.get(email="new@example.com")
        self.assertEqual(employee.employee_id, "E9")
        self.post("edit_record", "employees", employee.pk, **self.employee_data(designation="Lead"))
        employee.refresh_from_db()
        self.assertEqual(employee.designation, "Lead")
        self.assertContains(self.client.get(reverse("records", args=["employees"]), {"q": "E9"}), "New")
        self.post("delete_record", "employees", employee.pk)
        self.assertFalse(Employee.objects.filter(pk=employee.pk).exists())

    def test_duplicates_differing_only_in_case_are_rejected(self):
        self.add("departments", {"name": "engineering"}, status=200)
        self.add("employees", self.employee_data(employee_id="e1"), status=200)
        self.add("employees", self.employee_data(email="E1@EXAMPLE.com"), status=200)

    def test_editing_a_staff_linked_employee_keeps_the_login(self):
        staff = self.account("staffer", "HR Officer", is_staff=True)
        employee = self.person("E8", staff)
        page = self.client.get(reverse("edit_record", args=["employees", employee.pk]))
        self.assertContains(page, f'<option value="{staff.pk}" selected>')

    def test_employee_with_history_cannot_be_deleted(self):
        payroll = self.payroll()
        self.post("delete_record", "employees", self.worker.pk)
        self.assertTrue(Payroll.objects.filter(pk=payroll.pk).exists())
        self.assertTrue(Employee.objects.filter(pk=self.worker.pk).exists())

    def test_department_in_use_cannot_be_deleted(self):
        self.post("delete_record", "departments", self.dept.pk)
        self.assertTrue(Department.objects.filter(pk=self.dept.pk).exists())

    def test_deactivation_needs_a_last_day_and_closes_the_login(self):
        data = self.employee_data(employee_id="E2", email="e2@example.com", status="inactive", user=self.worker.user_id)
        url = reverse("edit_record", args=["employees", self.worker.pk])
        self.assertEqual(self.client.post(url, data).status_code, 200)
        self.assertEqual(self.client.post(url, {**data, "left_on": self.today}).status_code, 302)
        self.worker.user.refresh_from_db()
        self.assertFalse(self.worker.user.is_active)

    def test_reporting_line_cannot_loop(self):
        self.boss.manager = self.worker
        with self.assertRaises(ValidationError):
            self.boss.full_clean()

    def test_attendance_rules(self):
        data = {"employee": self.worker.pk, "date": self.today, "status": "present"}
        self.add("attendance", data)
        self.add("attendance", data, status=200)
        self.assertContains(self.add("attendance", {**data, "date": self.today + timedelta(days=1)}, status=200), "future date")
        self.assertContains(self.add("attendance", {**data, "date": "2019-12-31"}, status=200), "before the employee joined")
        past = self.today - timedelta(days=5)
        self.leave(start=past, status="approved")
        self.assertContains(self.add("attendance", {**data, "date": past}, status=200), "approved leave")
        self.add("attendance", {**data, "date": past, "status": "leave"})

    def test_records_after_the_last_working_day_are_rejected(self):
        self.worker.left_on = self.today - timedelta(days=40)
        self.worker.status = "inactive"
        self.worker.save()
        self.add("attendance", {"employee": self.worker.pk, "date": self.today, "status": "present"}, status=200)
        self.add("attendance", {"employee": self.worker.pk, "date": self.worker.left_on, "status": "present"})
        self.add("payroll", {"employee": self.worker.pk, "month": self.month, "basic_salary": 1, "allowances": 0,
                             "deductions": 0}, status=200)

    def test_dashboard_counts_only_active_staff(self):
        Attendance.objects.create(employee=self.other, date=self.today, status="present")
        self.other.status = "inactive"
        self.other.save()
        self.assertEqual(self.client.get(reverse("dashboard")).context["present"], 0)
        page = self.client.get(reverse("records", args=["departments"]))
        self.assertEqual(page.context["rows"][0]["cells"][2]["value"], 2)

    def test_csv_export_neutralises_formulas_and_is_audited(self):
        self.person("E7", first_name="=cmd()", last_name="x")
        text = self.client.get(reverse("export_records", args=["employees"])).content.decode("utf-8-sig")
        self.assertIn("'=cmd()", text)
        self.assertContains(self.client.get(reverse("records", args=["audit"])), "employees.csv")

    def test_seeding_twice_creates_no_overlapping_leave(self):
        call_command("seed_demo", stdout=StringIO())
        count = LeaveRequest.objects.count()
        with patch.object(timezone, "localdate", return_value=self.today + timedelta(days=1)):
            call_command("seed_demo", stdout=StringIO())
        self.assertEqual(LeaveRequest.objects.count(), count)


class PayrollTests(HRTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.hr)

    def data(self, **extra):
        return {"employee": self.worker.pk, "month": self.month, "basic_salary": "10000", "allowances": "1000",
                "deductions": "500", **extra}

    def test_calculation_and_validation(self):
        self.add("payroll", self.data())
        payroll = Payroll.objects.get()
        # Gross 11,000 - manual 500 = 10,500 before statutory; net also nets off the
        # auto-computed India statutory deductions (PF/ESI/PT/TDS).
        self.assertEqual(payroll.gross_salary, Decimal(11000))
        self.assertEqual(payroll.net_salary, Decimal(10500) - payroll.statutory_deductions)
        self.add("payroll", self.data(), status=200)
        self.assertContains(self.add("payroll", self.data(employee=self.other.pk, deductions="12000"), status=200), "cannot exceed")
        self.add("payroll", self.data(month="2019-12-01"), status=200)
        self.add("payroll", self.data(month="2099-01-01"), status=200)

    def test_zero_net_pay_is_valid_despite_float_rounding(self):
        self.add("payroll", self.data(basic_salary="43081.45", allowances="1100.77", deductions="44182.22"))

    def test_paid_payroll_is_locked(self):
        payroll = self.payroll()
        self.post("pay_record", payroll.pk)
        payroll.refresh_from_db()
        self.assertEqual((payroll.paid, payroll.paid_by), (True, self.hr))
        self.post("edit_record", "payroll", payroll.pk, **self.data(basic_salary="99"))
        self.post("delete_record", "payroll", payroll.pk)
        payroll.refresh_from_db()
        self.assertEqual(payroll.basic_salary, Decimal(10000))
        for change in (payroll.save, payroll.delete, Payroll.objects.filter(pk=payroll.pk).delete):
            with self.assertRaises(ValidationError), transaction.atomic():
                change()

    def test_monthly_run_skips_own_record(self):
        me = self.person("E6", self.hr)
        self.person("E5", joined_on=self.month + timedelta(days=9))  # Joined mid-month: still paid.
        self.person("E4", joined_on=date(2098, 1, 1))
        self.post("payroll_run", month=self.today, action="generate")
        self.assertEqual(Payroll.objects.count(), 5)
        self.post("payroll_run", month=self.today, action="generate")
        self.assertEqual(Payroll.objects.count(), 5)
        self.post("payroll_run", month=self.today, action="pay")
        self.assertEqual(list(Payroll.objects.filter(paid=False)), [me.payroll.get()])
        self.post("payroll_run", month="2099-01-01", action="generate", expect=200)

    def test_payslip_is_private(self):
        payroll = self.payroll()
        url = reverse("payslip", args=[payroll.pk])
        for user, status in ((self.hr, 200), (self.worker.user, 200), (self.boss.user, 403), (self.other.user, 403)):
            self.login(user)
            self.assertEqual(self.client.get(url).status_code, status, user)
