from decimal import Decimal

from django.urls import reverse

from ..models import Payroll, PayrollProfile, PayrollStatutory
from ..services import generate_payroll
from ..services_payroll import finalize_payroll
from .base import HRTestCase


class StatutoryComputationTests(HRTestCase):
    def _payroll(self, employee, basic, allowances=0):
        p = Payroll.objects.create(employee=employee, month=self.month,
                                   basic_salary=Decimal(basic), allowances=Decimal(allowances))
        return p

    def test_finalize_creates_statutory_with_pf(self):
        p = self._payroll(self.worker, 10000)
        finalize_payroll(p)
        st = PayrollStatutory.objects.get(payroll=p)
        self.assertEqual(st.pf_employee, Decimal("1200.00"))          # 12% of 10,000
        self.assertEqual(st.pf_employer_eps, Decimal("833.00"))        # 8.33% of 10,000, rounded
        self.assertEqual(st.pf_employer_epf, Decimal("367.00"))

    def test_esi_applies_for_low_gross(self):
        p = self._payroll(self.worker, 10000)
        finalize_payroll(p)
        st = p.statutory
        self.assertTrue(st.esi_applicable)
        self.assertEqual(st.esi_employee, Decimal("75.00"))
        self.assertEqual(st.esi_employer, Decimal("325.00"))

    def test_esi_not_applicable_above_ceiling(self):
        p = self._payroll(self.other, 30000)
        finalize_payroll(p)
        self.assertFalse(p.statutory.esi_applicable)
        self.assertEqual(p.statutory.esi_employee, Decimal("0.00"))

    def test_net_salary_includes_statutory_deductions(self):
        p = self._payroll(self.worker, 10000)
        p.deductions = Decimal("500")
        p.save()
        finalize_payroll(p)
        p.refresh_from_db()
        # gross 10,000 - manual 500 - (PF 1200 + ESI 75) = 8,225
        self.assertEqual(p.statutory_deductions, Decimal("1275.00"))
        self.assertEqual(p.net_salary, Decimal("8225.00"))

    def test_professional_tax_and_regime_from_profile(self):
        profile = PayrollProfile.objects.create(
            employee=self.other, pt_state="KA", tax_regime="old")
        self.assertEqual(profile.pt_state, "KA")
        p = self._payroll(self.other, 30000)
        finalize_payroll(p)
        st = p.statutory
        self.assertEqual(st.professional_tax, Decimal("200.00"))  # KA, gross > 25,000
        self.assertEqual(st.regime, "old")

    def test_pf_can_be_disabled(self):
        PayrollProfile.objects.create(employee=self.other, pf_enabled=False)
        p = self._payroll(self.other, 10000)
        finalize_payroll(p)
        self.assertEqual(p.statutory.pf_employee, Decimal("0.00"))

    def test_recompute_is_idempotent(self):
        p = self._payroll(self.worker, 10000)
        finalize_payroll(p)
        finalize_payroll(p)
        self.assertEqual(PayrollStatutory.objects.filter(payroll=p).count(), 1)

    def test_generate_payroll_computes_statutory(self):
        # self.worker has no payroll for an earlier valid month yet.
        month = self.month
        created, _ = generate_payroll(month)
        self.assertGreater(created, 0)
        self.assertTrue(PayrollStatutory.objects.filter(payroll__month=month).exists())


class ComplianceViewTests(HRTestCase):
    def setUp(self):
        super().setUp()
        p = Payroll.objects.create(employee=self.worker, month=self.month,
                                   basic_salary=Decimal("10000"))
        finalize_payroll(p)

    def test_register_requires_payroll_perm(self):
        self.login(self.worker.user)
        self.assertEqual(self.client.get(reverse("compliance_register")).status_code, 403)

    def test_register_shows_totals(self):
        self.login(self.hr)
        res = self.client.get(reverse("compliance_register") + f"?month={self.month:%Y-%m}")
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Statutory compliance register")

    def test_statutory_profile_edit_saves(self):
        self.login(self.hr)
        res = self.client.post(reverse("statutory_profile", args=[self.worker.pk]), {
            "pan": "ABCDE1234F", "uan": "", "pf_account_number": "", "esi_number": "",
            "tax_regime": "old", "pt_state": "KA", "pf_enabled": "on",
            "pf_on_ceiling": "on", "chapter_via_declared": "0"})
        self.assertEqual(res.status_code, 302)
        profile = PayrollProfile.objects.get(employee=self.worker)
        self.assertEqual(profile.pan, "ABCDE1234F")
        self.assertEqual(profile.pt_state, "KA")
