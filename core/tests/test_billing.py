from decimal import Decimal

from django.urls import reverse

from ..models import Employee, Invoice, Subscription
from ..services_billing import can_add_employee, seat_usage, subscribe
from .base import HRTestCase


class BillingServiceTests(HRTestCase):
    def test_subscribe_activates_plan_and_invoices(self):
        subscribe(self.org, "growth", actor=self.hr)
        self.org.refresh_from_db()
        self.assertEqual(self.org.plan, "growth")
        self.assertEqual(self.org.seats, 50)
        sub = Subscription.objects.get(organization=self.org)
        self.assertEqual(sub.status, Subscription.Status.ACTIVE)
        inv = Invoice.objects.get(organization=self.org)
        self.assertEqual(inv.amount, Decimal("2499"))
        self.assertEqual(inv.status, Invoice.Status.PAID)

    def test_free_plan_creates_no_invoice(self):
        subscribe(self.org, "free", actor=self.hr)
        self.assertEqual(Invoice.objects.filter(organization=self.org).count(), 0)

    def test_seat_usage_and_limit(self):
        self.org.seats = 3  # exactly the three active employees created in setUp
        self.org.save(update_fields=["seats"])
        usage = seat_usage(self.org)
        self.assertEqual(usage["used"], 3)
        self.assertFalse(can_add_employee(self.org))
        self.org.seats = 0  # unlimited
        self.org.save(update_fields=["seats"])
        self.assertTrue(can_add_employee(self.org))


class BillingViewTests(HRTestCase):
    def setUp(self):
        super().setUp()
        self.hr.membership.is_owner = True
        self.hr.membership.save(update_fields=["is_owner"])

    def test_non_owner_cannot_view_billing(self):
        self.login(self.worker.user)
        self.assertEqual(self.client.get(reverse("billing")).status_code, 403)

    def test_owner_sees_plans(self):
        self.login(self.hr)
        res = self.client.get(reverse("billing_plans"))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Growth")
        self.assertContains(res, "Enterprise")

    def test_checkout_moves_plan(self):
        self.login(self.hr)
        res = self.client.post(reverse("billing_checkout", args=["growth"]))
        self.assertRedirects(res, reverse("billing"))
        self.org.refresh_from_db()
        self.assertEqual(self.org.plan, "growth")

    def test_cancel_stops_renewal(self):
        subscribe(self.org, "growth", actor=self.hr)
        self.login(self.hr)
        self.client.post(reverse("billing_cancel"))
        sub = Subscription.objects.get(organization=self.org)
        self.assertTrue(sub.cancel_at_period_end)

    def test_seat_limit_blocks_add_employee(self):
        self.org.seats = 3
        self.org.save(update_fields=["seats"])
        self.login(self.hr)
        res = self.client.post(reverse("edit_record", args=["employees"]), {
            "employee_id": "E9", "first_name": "New", "last_name": "Hire",
            "email": "e9@example.com", "designation": "Dev", "department": self.dept.pk,
            "monthly_salary": "10000", "joined_on": "2021-01-01", "status": "active"})
        self.assertEqual(res.status_code, 200)  # re-rendered with error, not saved
        self.assertFalse(Employee.all_objects.filter(employee_id="E9").exists())
