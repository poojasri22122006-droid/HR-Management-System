from decimal import Decimal

from django.urls import reverse

from ..models import Organization, Payroll, PayrollProfile
from ..services_filings import (
    financial_year_start,
    form16_data,
    fy_label,
    monthly_challans,
)
from ..services_payroll import finalize_payroll
from .base import HRTestCase


class ChallanServiceTests(HRTestCase):
    def setUp(self):
        super().setUp()
        p = Payroll.objects.create(employee=self.worker, month=self.month,
                                   basic_salary=Decimal("10000"))
        finalize_payroll(p)

    def test_pf_account_heads(self):
        data = monthly_challans(self.org, self.month)
        pf = data["pf"]
        self.assertEqual(pf["ac1"], Decimal("1567.00"))    # EE 1200 + ER EPF 367
        self.assertEqual(pf["ac10"], Decimal("833.00"))    # EPS 8.33%
        self.assertEqual(pf["ac2"], Decimal("500.00"))     # admin, min 500
        self.assertEqual(pf["ac21"], Decimal("50.00"))     # EDLI 0.5%
        self.assertEqual(pf["total"], Decimal("2950.00"))

    def test_esi_and_tds_totals(self):
        data = monthly_challans(self.org, self.month)
        self.assertEqual(data["esi"]["total"], Decimal("400.00"))   # 75 + 325
        self.assertEqual(data["tds"]["total"], Decimal("0.00"))     # new regime, low pay

    def test_org_scoped(self):
        """Challans for an organization with no payroll are all zero."""
        empty = Organization.objects.create(name="Empty Co", slug="empty-co")
        data = monthly_challans(empty, self.month)
        self.assertEqual(data["pf"]["total"], Decimal("0.00"))
        self.assertEqual(data["employees"], 0)


class Form16ServiceTests(HRTestCase):
    def test_form16_aggregates_the_year(self):
        PayrollProfile.objects.create(employee=self.worker, pt_state="KA", tax_regime="old")
        start_year = financial_year_start(self.today)
        p = Payroll.objects.create(employee=self.worker, month=self.month,
                                   basic_salary=Decimal("40000"), allowances=Decimal("2000"))
        finalize_payroll(p)
        data = form16_data(self.worker, start_year)
        self.assertEqual(data["gross"], Decimal("42000.00"))
        self.assertEqual(data["fy_label"], fy_label(start_year))
        self.assertEqual(data["pf_annual"], p.statutory.pf_employee)
        self.assertEqual(data["tds_deducted"], p.statutory.tds)
        # Computation line items are present and consistent.
        comp = data["computation"]
        self.assertIn("taxable_income", comp)
        self.assertEqual(sum(data["quarters"].values()), p.statutory.tds)


class FilingsViewTests(HRTestCase):
    def setUp(self):
        super().setUp()
        p = Payroll.objects.create(employee=self.worker, month=self.month,
                                   basic_salary=Decimal("10000"))
        finalize_payroll(p)

    def test_filings_requires_payroll_perm(self):
        self.login(self.worker.user)
        self.assertEqual(self.client.get(reverse("filings")).status_code, 403)

    def test_filings_page_renders(self):
        self.login(self.hr)
        res = self.client.get(reverse("filings") + f"?month={self.month:%Y-%m}")
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Filings")
        self.assertContains(res, "Form 16")

    def test_challan_pdf_downloads(self):
        self.login(self.hr)
        res = self.client.get(reverse("challan_pdf") + f"?month={self.month:%Y-%m}")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res["Content-Type"], "application/pdf")
        self.assertEqual(b"".join(res.streaming_content)[:4], b"%PDF")

    def test_form16_pdf_downloads(self):
        self.login(self.hr)
        res = self.client.get(reverse("form16_pdf", args=[self.worker.pk]))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res["Content-Type"], "application/pdf")
        self.assertEqual(b"".join(res.streaming_content)[:4], b"%PDF")

    def test_form16_pdf_requires_perm(self):
        self.login(self.worker.user)
        self.assertEqual(
            self.client.get(reverse("form16_pdf", args=[self.worker.pk])).status_code, 403)
