"""Multi-tenant isolation: data from one organization must never be visible,
editable, or collidable with another's."""
from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from .. import tenancy
from ..models import Department, Employee, Membership, Organization
from .base import PASSWORD, HRTestCase


class IsolationTests(HRTestCase):
    def setUp(self):
        super().setUp()
        # A second organization with its own data.
        self.org_b = Organization.objects.create(name="Other Co", slug="otherco")
        with tenancy.use_organization(self.org_b):
            self.dept_b = Department.objects.create(name="Sales")
            self.emp_b = Employee.objects.create(
                employee_id="B1", first_name="Bee", last_name="Two", email="b1@example.com",
                department=self.dept_b, designation="Rep", monthly_salary=Decimal(1000),
                joined_on=date(2021, 1, 1))

    def test_queryset_scoped_to_current_org(self):
        with tenancy.use_organization(self.org):
            self.assertNotIn(self.emp_b, Employee.objects.all())
            self.assertIn(self.worker, Employee.objects.all())
        with tenancy.use_organization(self.org_b):
            self.assertIn(self.emp_b, Employee.objects.all())
            self.assertNotIn(self.worker, Employee.objects.all())

    def test_new_rows_are_stamped_with_current_org(self):
        with tenancy.use_organization(self.org_b):
            d = Department.objects.create(name="Marketing")
        self.assertEqual(d.organization, self.org_b)

    def test_same_name_allowed_across_orgs_but_not_within(self):
        # 'Engineering' exists in org A (from the base fixture); org B may reuse it.
        with tenancy.use_organization(self.org_b):
            Department.objects.create(name="Engineering")  # no clash across tenants
        from django.db import IntegrityError, transaction
        with tenancy.use_organization(self.org), self.assertRaises(IntegrityError), transaction.atomic():
            Department.objects.create(name="Engineering")  # clash within the same tenant

    def test_employee_id_unique_per_org_not_globally(self):
        with tenancy.use_organization(self.org_b):
            # 'E2' is the base worker's id in org A; reusing it in org B is fine.
            Employee.objects.create(employee_id="E2", first_name="X", last_name="Y",
                                    email="x@other.com", department=self.dept_b, designation="R",
                                    monthly_salary=Decimal(1), joined_on=date(2021, 1, 1))

    def test_unscoped_manager_sees_all_tenants(self):
        ids = set(Employee.all_objects.values_list("organization_id", flat=True))
        self.assertIn(self.org.pk, ids)
        self.assertIn(self.org_b.pk, ids)


class CrossTenantRequestTests(HRTestCase):
    """A logged-in user from org A must not reach org B's records over HTTP."""

    def setUp(self):
        super().setUp()
        self.org_b = Organization.objects.create(name="Other Co", slug="otherco")
        with tenancy.use_organization(self.org_b):
            self.dept_b = Department.objects.create(name="Sales")
            self.emp_b = Employee.objects.create(
                employee_id="B1", first_name="Bee", last_name="Two", email="b1@example.com",
                department=self.dept_b, designation="Rep", monthly_salary=Decimal(1000),
                joined_on=date(2021, 1, 1))

    def test_admin_cannot_open_other_orgs_employee(self):
        # self.hr is an HR Admin in org A (membership created by the base harness).
        self.login(self.hr)
        response = self.client.get(reverse("employee_detail", args=[self.emp_b.pk]))
        self.assertEqual(response.status_code, 404)

    def test_admin_only_lists_own_org_employees(self):
        self.login(self.hr)
        response = self.client.get(reverse("records", args=["employees"]))
        self.assertNotContains(response, "b1@example.com")

    def test_middleware_resolves_org_from_membership(self):
        self.login(self.hr)
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.wsgi_request.organization, self.org)


class SignupTests(TestCase):
    def test_signup_creates_org_owner_and_membership(self):
        response = self.client.post(reverse("signup"), {
            "company_name": "Acme Pvt Ltd", "slug": "acme",
            "full_name": "Asha Rao", "email": "asha@acme.test",
            "password1": PASSWORD, "password2": PASSWORD})
        self.assertEqual(response.status_code, 302)
        org = Organization.objects.get(slug="acme")
        membership = Membership.objects.get(organization=org)
        self.assertTrue(membership.is_owner)
        self.assertTrue(membership.user.groups.filter(name="HR Admin").exists())

    def test_slug_must_be_unique(self):
        Organization.objects.create(name="Taken", slug="acme")
        response = self.client.post(reverse("signup"), {
            "company_name": "Acme Two", "slug": "acme",
            "full_name": "B C", "email": "bc@acme.test",
            "password1": PASSWORD, "password2": PASSWORD})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Membership.objects.filter(user__email="bc@acme.test").exists())
