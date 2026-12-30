from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .. import tenancy
from ..models import Department, Employee, LeaveRequest, Membership, Organization, Payroll

PASSWORD = "demo-test-strong-123"


def next_working_day(start):
    while start.weekday() >= 5:
        start += timedelta(days=1)
    return start


class HRTestCase(TestCase):
    """People: hr (HR Admin), boss (manager of worker), worker, other."""

    @classmethod
    def setUpTestData(cls):
        cls.today = timezone.localdate()
        cls.month = cls.today.replace(day=1)
        cls.monday = cls.today + timedelta(days=7 - cls.today.weekday())  # Always in the future.
        cls.org = Organization.objects.create(name="Test Co", slug="testco")
        tenancy.set_current_organization(cls.org)
        cls.dept = Department.objects.create(name="Engineering")
        cls.hr = cls.account("hr", "HR Admin")
        cls.boss = cls.person("E1", cls.account("boss"))
        cls.worker = cls.person("E2", cls.account("worker"), manager=cls.boss)
        cls.other = cls.person("E3", cls.account("other"))

    @staticmethod
    def account(name, *roles, **extra):
        user = get_user_model().objects.create_user(name, f"{name}@example.com", PASSWORD, **extra)
        user.groups.set(Group.objects.filter(name__in=roles))
        org = tenancy.get_current_organization()
        if org is not None:
            Membership.objects.get_or_create(user=user, defaults={"organization": org})
        return user

    @classmethod
    def person(cls, code, user=None, **extra):
        values = {"first_name": user.username.title() if user else code, "email": f"{code.lower()}@example.com",
                  "designation": "Developer", "department": cls.dept, "monthly_salary": Decimal(10000),
                  "joined_on": date(2020, 1, 1), "user": user, **extra}
        return Employee.objects.create(employee_id=code, **values)

    def setUp(self):
        # Keep the tenant active for direct ORM writes in a test; cleared again in
        # tearDown so it never leaks into other test classes.
        tenancy.set_current_organization(self.org)

    def tearDown(self):
        tenancy.clear_current_organization()

    def login(self, user):
        self.client.logout()
        self.client.force_login(user, backend="django.contrib.auth.backends.ModelBackend")

    def leave(self, employee=None, start=None, days=1, **extra):
        start = start or self.monday
        values = {"leave_type": "casual", "reason": "Appointment", **extra}
        return LeaveRequest.objects.create(employee=employee or self.worker, start_date=start,
                                           end_date=start + timedelta(days=days - 1), **values)

    def payroll(self, employee=None, **extra):
        return Payroll.objects.create(employee=employee or self.worker, month=extra.pop("month", self.month),
                                      basic_salary=Decimal(10000), **extra)

    def add(self, section, data, status=302):
        response = self.client.post(reverse("edit_record", args=[section]), data)
        self.assertEqual(response.status_code, status,
                         response.context["form"].errors if response.context and "form" in response.context else "")
        return response

    def post(self, name, *args, expect=302, **data):
        response = self.client.post(reverse(name, args=args), data)
        self.assertEqual(response.status_code, expect)
        return response
