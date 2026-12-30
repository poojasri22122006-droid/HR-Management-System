from datetime import timedelta

from django.core.exceptions import ValidationError
from django.urls import reverse

from .. import services
from ..models import Attendance, Holiday, LeaveRequest
from .base import HRTestCase


class LeaveTests(HRTestCase):
    def apply(self, status=302, days=1, **extra):
        data = {"leave_type": "casual", "start_date": self.monday, "end_date": self.monday + timedelta(days=days - 1),
                "reason": "Appointment", **extra}
        response = self.client.post(reverse("apply_leave"), data)
        self.assertEqual(response.status_code, status)
        return response

    def test_overlap_is_reported_once(self):
        self.login(self.worker.user)
        self.apply()
        self.assertEqual(len(self.apply(status=200).context["form"].non_field_errors()), 1)

    def test_weekends_and_holidays_are_not_counted(self):
        Holiday.objects.create(date=self.monday, name="Festival")
        self.assertEqual(self.leave(days=8).working_days(), 5)
        self.login(self.worker.user)
        self.assertContains(self.apply(status=200, start_date=self.monday + timedelta(days=12),
                                       end_date=self.monday + timedelta(days=13)), "weekends or holidays")

    def test_balance_is_enforced(self):
        self.login(self.worker.user)
        self.assertContains(self.apply(status=200, days=40), "Not enough casual leave")
        self.apply(days=40, leave_type="other")

    def test_invalid_input_is_a_form_error(self):
        self.login(self.worker.user)
        self.apply(status=200, leave_type="zzz")
        self.apply(status=200, end_date=self.monday - timedelta(days=1))
        self.apply(status=200, end_date="9999-12-31")

    def test_only_manager_or_hr_decides_and_never_the_requester(self):
        leave = self.leave()
        for user in (self.worker.user, self.other.user):
            self.login(user)
            self.post("decide_leave", leave.pk, "approved", expect=403)
        self.login(self.boss.user)
        self.assertEqual(self.client.get(reverse("decide_leave", args=[leave.pk, "approved"])).status_code, 405)
        self.post("decide_leave", leave.pk, "approved")
        leave.refresh_from_db()
        self.assertEqual((leave.status, leave.decided_by), ("approved", self.boss.user))
        self.post("decide_leave", leave.pk, "rejected")
        leave.refresh_from_db()
        self.assertEqual(leave.status, "approved")

    def test_hr_cannot_approve_own_leave(self):
        leave = self.leave(self.person("E6", self.hr))
        self.login(self.hr)
        self.post("decide_leave", leave.pk, "approved", expect=403)
        self.add("leaves", {"employee": leave.employee_id, "leave_type": "sick", "reason": "x",
                            "start_date": self.monday + timedelta(days=1), "end_date": self.monday + timedelta(days=1)}, status=200)

    def test_approval_reconciles_attendance(self):
        day = self.today
        while day.weekday() >= 5:
            day -= timedelta(days=1)
        record = Attendance.objects.create(employee=self.worker, date=day, status="present")
        leave = self.leave(start=day)
        with self.assertRaises(ValidationError):
            services.decide_leave(self.hr, leave.pk, "approved")
        record.status = "absent"
        record.save()
        services.decide_leave(self.hr, leave.pk, "approved")
        record.refresh_from_db()
        self.assertEqual(record.status, "leave")

    def test_cancellation(self):
        leave = self.leave(status="approved")
        self.login(self.other.user)
        self.post("cancel_leave", leave.pk, expect=403)
        self.login(self.worker.user)
        self.post("cancel_leave", leave.pk)
        leave.refresh_from_db()
        self.assertEqual(leave.status, "cancelled")
        started = self.leave(start=self.today, status="approved")
        self.post("cancel_leave", started.pk)
        started.refresh_from_db()
        self.assertEqual(started.status, "approved")

    def test_approved_leave_cannot_be_deleted_or_edited(self):
        leave = self.leave(status="approved")
        self.login(self.hr)
        self.post("delete_record", "leaves", leave.pk)
        self.post("edit_record", "leaves", leave.pk)
        self.assertTrue(LeaveRequest.objects.filter(pk=leave.pk, status="approved").exists())


class PortalTests(HRTestCase):
    def test_portal_and_clock(self):
        self.login(self.worker.user)
        self.assertRedirects(self.client.get(reverse("dashboard")), reverse("portal"))
        self.post("clock", "out")
        self.assertFalse(Attendance.objects.exists())
        for direction in ("in", "in", "out", "out"):
            self.post("clock", direction)
        record = Attendance.objects.get()
        self.assertTrue(record.check_in and record.check_out)

    def test_account_without_a_profile_gets_an_explanation(self):
        self.login(self.account("nobody"))
        self.assertContains(self.client.get(reverse("portal")), "not linked", status_code=403)

    def test_team_page(self):
        self.leave()
        self.login(self.boss.user)
        self.assertContains(self.client.get(reverse("team")), "Appointment")
        self.login(self.worker.user)
        self.assertEqual(self.client.get(reverse("team")).status_code, 403)
