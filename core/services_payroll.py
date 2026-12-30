"""India payroll: turn the pure statutory engine into stored payslip figures."""
from decimal import Decimal

from django.db import transaction

from . import payroll_india as pi
from .models import PayrollProfile, PayrollStatutory
from .services_hr import snapshot_components


def statutory_profile(employee):
    """The employee's statutory settings, created with safe defaults on first use."""
    profile, _ = PayrollProfile.objects.get_or_create(employee=employee)
    return profile


@transaction.atomic
def compute_statutory(payroll):
    """Compute PF / ESI / PT / TDS for one payslip and freeze it."""
    employee = payroll.employee
    profile = statutory_profile(employee)
    gross = payroll.gross_salary
    pf_wages = payroll.basic_salary  # Basic (+DA) is the PF wage base

    pf = (pi.provident_fund(pf_wages, on_ceiling=profile.pf_on_ceiling)
          if profile.pf_enabled else
          {"wages": Decimal("0"), "employee": Decimal("0"), "employer_epf": Decimal("0"),
           "employer_eps": Decimal("0")})
    esi = pi.esi(gross)
    pt = pi.professional_tax(gross, profile.pt_state)
    tds = pi.monthly_tds(gross, regime=profile.tax_regime,
                         chapter_via=profile.chapter_via_declared)
    taxable = pi.income_tax_annual(gross * 12, regime=profile.tax_regime,
                                   chapter_via=profile.chapter_via_declared)["taxable_income"]

    values = {
        "regime": profile.tax_regime,
        "pf_wages": pf["wages"], "pf_employee": pf["employee"],
        "pf_employer_epf": pf["employer_epf"], "pf_employer_eps": pf["employer_eps"],
        "esi_applicable": esi["applicable"], "esi_wages": esi["wages"],
        "esi_employee": esi["employee"], "esi_employer": esi["employer"],
        "professional_tax": pt, "tds": tds, "taxable_income": taxable,
    }
    statutory, _ = PayrollStatutory.objects.update_or_create(payroll=payroll, defaults=values)
    return statutory


@transaction.atomic
def finalize_payroll(payroll):
    """Snapshot recurring components and compute statutory deductions."""
    snapshot_components(payroll)
    return compute_statutory(payroll)
