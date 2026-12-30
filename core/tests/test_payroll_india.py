"""Hand-verified unit tests for the India statutory payroll engine."""
from decimal import Decimal

from django.test import SimpleTestCase

from .. import payroll_india as pi


def D(x):
    return Decimal(str(x))


class ProvidentFundTests(SimpleTestCase):
    def test_above_ceiling_capped(self):
        pf = pi.provident_fund(20000)
        self.assertEqual(pf["employee"], D("1800.00"))
        self.assertEqual(pf["employer_eps"], D("1250.00"))
        self.assertEqual(pf["employer_epf"], D("550.00"))
        self.assertEqual(pf["employer_total"], D("1800.00"))

    def test_below_ceiling(self):
        pf = pi.provident_fund(12000)
        self.assertEqual(pf["employee"], D("1440.00"))
        self.assertEqual(pf["employer_eps"], D("1000.00"))  # 8.33% of 12,000, rupee-rounded
        self.assertEqual(pf["employer_epf"], D("440.00"))

    def test_without_ceiling_uses_full_basic(self):
        pf = pi.provident_fund(20000, on_ceiling=False)
        self.assertEqual(pf["employee"], D("2400.00"))
        self.assertEqual(pf["employer_eps"], D("1250.00"))  # EPS still capped at ceiling
        self.assertEqual(pf["employer_epf"], D("1150.00"))

    def test_zero(self):
        self.assertEqual(pi.provident_fund(0)["employee"], D("0.00"))


class ESITests(SimpleTestCase):
    def test_applicable(self):
        e = pi.esi(18000)
        self.assertTrue(e["applicable"])
        self.assertEqual(e["employee"], D("135.00"))
        self.assertEqual(e["employer"], D("585.00"))

    def test_rounds_up_to_rupee(self):
        e = pi.esi(10001)
        self.assertEqual(e["employee"], D("76.00"))   # 75.0075 -> 76
        self.assertEqual(e["employer"], D("326.00"))  # 325.0325 -> 326

    def test_boundary_21000_applies(self):
        e = pi.esi(21000)
        self.assertTrue(e["applicable"])
        self.assertEqual(e["employee"], D("158.00"))
        self.assertEqual(e["employer"], D("683.00"))

    def test_above_ceiling_not_applicable(self):
        e = pi.esi(25000)
        self.assertFalse(e["applicable"])
        self.assertEqual(e["employee"], D("0.00"))


class ProfessionalTaxTests(SimpleTestCase):
    def test_karnataka(self):
        self.assertEqual(pi.professional_tax(30000, "KA"), D("200.00"))
        self.assertEqual(pi.professional_tax(20000, "KA"), D("0.00"))

    def test_maharashtra(self):
        self.assertEqual(pi.professional_tax(5000, "MH"), D("0.00"))
        self.assertEqual(pi.professional_tax(8000, "MH"), D("175.00"))
        self.assertEqual(pi.professional_tax(15000, "MH"), D("200.00"))

    def test_west_bengal(self):
        self.assertEqual(pi.professional_tax(30000, "WB"), D("150.00"))
        self.assertEqual(pi.professional_tax(9000, "WB"), D("0.00"))

    def test_tamil_nadu(self):
        self.assertEqual(pi.professional_tax(50000, "TN"), D("690.00"))

    def test_no_pt_state(self):
        self.assertEqual(pi.professional_tax(90000, "DL"), D("0.00"))
        self.assertEqual(pi.professional_tax(90000, None), D("0.00"))
        self.assertEqual(pi.professional_tax(90000, ""), D("0.00"))

    def test_case_insensitive(self):
        self.assertEqual(pi.professional_tax(30000, "ka"), D("200.00"))


class IncomeTaxNewRegimeTests(SimpleTestCase):
    def test_rebate_makes_12L_tax_free(self):
        r = pi.income_tax_annual(1200000, regime="new")
        self.assertEqual(r["taxable_income"], D("1125000.00"))
        self.assertEqual(r["total_tax"], D("0.00"))

    def test_mid_income(self):
        r = pi.income_tax_annual(1500000, regime="new")
        self.assertEqual(r["taxable_income"], D("1425000.00"))
        self.assertEqual(r["total_tax"], D("97500.00"))

    def test_low_income_tax_free(self):
        self.assertEqual(pi.income_tax_annual(800000, regime="new")["total_tax"], D("0.00"))

    def test_high_income_all_slabs(self):
        r = pi.income_tax_annual(2500000, regime="new")
        self.assertEqual(r["taxable_income"], D("2425000.00"))
        self.assertEqual(r["total_tax"], D("319800.00"))


class IncomeTaxOldRegimeTests(SimpleTestCase):
    def test_without_deductions(self):
        r = pi.income_tax_annual(600000, regime="old")
        self.assertEqual(r["taxable_income"], D("550000.00"))
        self.assertEqual(r["total_tax"], D("23400.00"))

    def test_chapter_via_can_zero_it_out(self):
        r = pi.income_tax_annual(600000, regime="old", chapter_via=150000)
        self.assertEqual(r["taxable_income"], D("400000.00"))
        self.assertEqual(r["total_tax"], D("0.00"))  # rebate under 5L

    def test_chapter_via_ignored_in_new_regime(self):
        with_ded = pi.income_tax_annual(1500000, regime="new", chapter_via=150000)
        without = pi.income_tax_annual(1500000, regime="new")
        self.assertEqual(with_ded["total_tax"], without["total_tax"])


class MonthlyTDSTests(SimpleTestCase):
    def test_spreads_annual_liability(self):
        self.assertEqual(pi.monthly_tds(125000, regime="new"), D("8125.00"))

    def test_tax_free_salary_has_no_tds(self):
        self.assertEqual(pi.monthly_tds(90000, regime="new"), D("0.00"))

    def test_remaining_months(self):
        # Same annual liability, spread over fewer months -> higher monthly.
        full = pi.monthly_tds(125000, regime="new", months_remaining=12)
        half = pi.monthly_tds(125000, regime="new", months_remaining=6)
        self.assertEqual(half, (full * 2).quantize(Decimal("0.01")))


class ChallanHeadTests(SimpleTestCase):
    def test_epf_admin_minimum(self):
        self.assertEqual(pi.epf_admin_charges(50000), D("500.00"))   # 0.5% = 250, min 500
        self.assertEqual(pi.epf_admin_charges(200000), D("1000.00"))
        self.assertEqual(pi.epf_admin_charges(0), D("0.00"))

    def test_edli(self):
        self.assertEqual(pi.edli_charges(100000), D("500.00"))
        self.assertEqual(pi.edli_charges(90000), D("450.00"))


class Form16Tests(SimpleTestCase):
    def test_new_regime_only_standard_deduction(self):
        r = pi.form16_tax(1500000, regime="new", pf_annual=100000, professional_tax=2400)
        self.assertEqual(r["taxable_income"], D("1425000.00"))
        self.assertEqual(r["chapter_80c"], D("0.00"))     # not allowed in new regime
        self.assertEqual(r["total_tax"], D("97500.00"))

    def test_old_regime_full_breakdown(self):
        r = pi.form16_tax(1000000, regime="old", pf_annual=60000,
                          professional_tax=2400, other_chapter_via=25000)
        self.assertEqual(r["chapter_80c"], D("60000.00"))
        self.assertEqual(r["taxable_income"], D("862600.00"))
        self.assertEqual(r["total_tax"], D("88420.80"))

    def test_old_regime_80c_capped(self):
        r = pi.form16_tax(700000, regime="old", pf_annual=50000,
                          professional_tax=2400, other_80c=100000)
        self.assertEqual(r["chapter_80c"], D("150000.00"))  # capped at 1.5L
        self.assertEqual(r["total_tax"], D("0.00"))         # rebate under 5L
