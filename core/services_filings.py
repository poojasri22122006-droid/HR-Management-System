"""Payroll filings: monthly statutory challans and annual Form 16 data.

Pure aggregation over stored payslips (`PayrollStatutory`) plus the statutory
engine; no new persisted state. Figures are India FY 2025-26.
"""
from collections import defaultdict
from datetime import date
from decimal import Decimal

from . import payroll_india as pi
from .models import Payroll, PayrollStatutory
from .services_payroll import statutory_profile

Q = Decimal("0.01")


def financial_year_start(d):
    """The start year of the Indian financial year (Apr-Mar) containing ``d``."""
    return d.year if d.month >= 4 else d.year - 1


def fy_bounds(start_year):
    return date(start_year, 4, 1), date(start_year + 1, 3, 31)


def fy_label(start_year):
    return f"{start_year}-{str(start_year + 1)[-2:]}"


def monthly_challans(organization, month):
    """Statutory challans to remit for one month: PF (EPFO account heads), ESI,
    professional tax (by state) and TDS (ITNS 281)."""
    rows = list(PayrollStatutory.objects.filter(
        payroll__month=month, payroll__organization=organization)
        .select_related("payroll__employee__payroll_profile"))

    pf_wages = sum((r.pf_wages for r in rows), Decimal("0"))
    pf_ee = sum((r.pf_employee for r in rows), Decimal("0"))
    pf_er_epf = sum((r.pf_employer_epf for r in rows), Decimal("0"))
    eps = sum((r.pf_employer_eps for r in rows), Decimal("0"))
    esi_ee = sum((r.esi_employee for r in rows), Decimal("0"))
    esi_er = sum((r.esi_employer for r in rows), Decimal("0"))
    tds = sum((r.tds for r in rows), Decimal("0"))

    pt_by_state = defaultdict(lambda: Decimal("0"))
    for r in rows:
        if r.professional_tax:
            profile = getattr(r.payroll.employee, "payroll_profile", None)
            state = (profile.pt_state if profile else "") or "—"
            pt_by_state[state] += r.professional_tax

    ac1 = (pf_ee + pf_er_epf).quantize(Q)   # A/c 1: EPF (EE 12% + ER 3.67%)
    ac10 = eps.quantize(Q)                   # A/c 10: EPS (8.33%)
    ac2 = pi.epf_admin_charges(pf_wages)     # A/c 2: admin
    ac21 = pi.edli_charges(pf_wages)         # A/c 21: EDLI
    return {
        "month": month, "employees": len(rows),
        "pf": {"wages": pf_wages.quantize(Q), "ac1": ac1, "ac10": ac10, "ac2": ac2,
               "ac21": ac21, "total": (ac1 + ac10 + ac2 + ac21).quantize(Q)},
        "esi": {"employee": esi_ee.quantize(Q), "employer": esi_er.quantize(Q),
                "total": (esi_ee + esi_er).quantize(Q)},
        "pt": {"by_state": dict(pt_by_state),
               "total": sum(pt_by_state.values(), Decimal("0")).quantize(Q)},
        "tds": {"total": tds.quantize(Q)},
    }


def _quarter(month):
    # Indian TDS quarters: Q1 Apr-Jun, Q2 Jul-Sep, Q3 Oct-Dec, Q4 Jan-Mar.
    return {4: "Q1", 5: "Q1", 6: "Q1", 7: "Q2", 8: "Q2", 9: "Q2",
            10: "Q3", 11: "Q3", 12: "Q3", 1: "Q4", 2: "Q4", 3: "Q4"}[month]


def form16_data(employee, start_year):
    """Aggregate an employee's payslips for a financial year into a Form 16."""
    start, end = fy_bounds(start_year)
    payslips = list(Payroll.objects.filter(employee=employee, month__gte=start, month__lte=end)
                    .prefetch_related("lines").select_related("statutory").order_by("month"))
    profile = statutory_profile(employee)

    gross = sum((p.gross_salary for p in payslips), Decimal("0"))
    pf_annual = sum((p.statutory.pf_employee for p in payslips if hasattr(p, "statutory")), Decimal("0"))
    pt_annual = sum((p.statutory.professional_tax for p in payslips if hasattr(p, "statutory")), Decimal("0"))
    tds_deducted = sum((p.statutory.tds for p in payslips if hasattr(p, "statutory")), Decimal("0"))

    comp = pi.form16_tax(gross, regime=profile.tax_regime, pf_annual=pf_annual,
                         professional_tax=pt_annual,
                         other_chapter_via=profile.chapter_via_declared)

    quarters = {"Q1": Decimal("0"), "Q2": Decimal("0"), "Q3": Decimal("0"), "Q4": Decimal("0")}
    for p in payslips:
        if hasattr(p, "statutory"):
            quarters[_quarter(p.month.month)] += p.statutory.tds

    return {
        "employee": employee, "profile": profile, "start_year": start_year,
        "fy_label": fy_label(start_year), "assessment_year": fy_label(start_year + 1),
        "payslips": payslips, "gross": gross.quantize(Q), "pf_annual": pf_annual.quantize(Q),
        "pt_annual": pt_annual.quantize(Q), "tds_deducted": tds_deducted.quantize(Q),
        "computation": comp, "quarters": {k: v.quantize(Q) for k, v in quarters.items()},
        "balance_payable": (comp["total_tax"] - tds_deducted).quantize(Q),
    }
