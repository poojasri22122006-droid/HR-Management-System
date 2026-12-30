"""India statutory payroll engine — pure, deterministic calculations.

Everything here is a pure function over Decimals: no models, no I/O. That keeps
the compliance maths independently testable (see ``tests/test_payroll_india.py``)
and easy to audit against the statute.

Covered:
  * Provident Fund (EPF/EPS) — Employees' Provident Funds Act, 1952
  * ESI — Employees' State Insurance Act, 1948
  * Professional Tax — state slabs (the states that levy it)
  * TDS on salary — Income-tax Act s.192, new & old regimes (FY 2025-26)

The figures (rates, ceilings, slabs) are gathered in constants at the top so a
future financial year is a data change, not a logic change. They reflect the
rules in force for FY 2025-26 (AY 2026-27); verify against the latest
notifications before using for real filings.
"""
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

TWO = Decimal("0.01")
RUPEE = Decimal("1")


def _money(value):
    return Decimal(value).quantize(TWO, rounding=ROUND_HALF_UP)


def _rupees_up(value):
    """Round up to the next whole rupee (ESI convention)."""
    return Decimal(value).quantize(RUPEE, rounding=ROUND_CEILING)


# --- Provident Fund (EPF) -------------------------------------------------------
PF_RATE = Decimal("0.12")          # employee & employer each
PF_WAGE_CEILING = Decimal("15000")  # statutory monthly ceiling
EPS_RATE = Decimal("0.0833")       # employer share routed to pension (of ceiling)
EPS_WAGE_CEILING = Decimal("15000")


def provident_fund(pf_wages, *, on_ceiling=True):
    """Employee & employer PF for one month.

    ``pf_wages`` is Basic + DA. When ``on_ceiling`` (the common compliance
    choice) contributions are computed on min(wages, 15,000); otherwise on the
    full wages. Employer's 12% splits into EPS (8.33% of the pension ceiling)
    and the balance to EPF.
    """
    pf_wages = Decimal(pf_wages)
    if pf_wages <= 0:
        return {"wages": _money(0), "employee": _money(0), "employer_epf": _money(0),
                "employer_eps": _money(0), "employer_total": _money(0)}
    base = min(pf_wages, PF_WAGE_CEILING) if on_ceiling else pf_wages
    employee = _money(base * PF_RATE)
    employer_total = _money(base * PF_RATE)
    eps_base = min(pf_wages, EPS_WAGE_CEILING)
    # EPFO rounds the pension share to the nearest rupee (8.33% of 15,000 = 1,250).
    employer_eps = _money((eps_base * EPS_RATE).quantize(RUPEE, rounding=ROUND_HALF_UP))
    employer_epf = _money(employer_total - employer_eps)
    return {"wages": _money(base), "employee": employee, "employer_epf": employer_epf,
            "employer_eps": employer_eps, "employer_total": employer_total}


# --- ESI ------------------------------------------------------------------------
ESI_GROSS_CEILING = Decimal("21000")      # monthly gross at or below which ESI applies
ESI_EMPLOYEE_RATE = Decimal("0.0075")     # 0.75%
ESI_EMPLOYER_RATE = Decimal("0.0325")     # 3.25%


def esi(gross_wages):
    """Employee & employer ESI. Applies only when monthly gross <= 21,000.
    Each share is rounded up to the next rupee, per ESIC rules."""
    gross_wages = Decimal(gross_wages)
    if gross_wages <= 0 or gross_wages > ESI_GROSS_CEILING:
        return {"applicable": False, "wages": _money(gross_wages if gross_wages > 0 else 0),
                "employee": _money(0), "employer": _money(0)}
    return {"applicable": True, "wages": _money(gross_wages),
            "employee": _money(_rupees_up(gross_wages * ESI_EMPLOYEE_RATE)),
            "employer": _money(_rupees_up(gross_wages * ESI_EMPLOYER_RATE))}


# --- Professional Tax (state slabs, monthly) ------------------------------------
# Each slab is (upper_bound_inclusive, monthly_tax). None upper bound = no ceiling.
# States not listed (e.g. Delhi, Haryana, UP, Uttarakhand) do not levy PT.
PT_STATES = {
    "KA": [(25000, Decimal("0")), (None, Decimal("200"))],
    "MH": [(7500, Decimal("0")), (10000, Decimal("175")), (None, Decimal("200"))],
    "WB": [(10000, Decimal("0")), (15000, Decimal("110")), (25000, Decimal("130")),
           (40000, Decimal("150")), (None, Decimal("200"))],
    "TN": [(21000, Decimal("0")), (30000, Decimal("135")), (45000, Decimal("315")),
           (60000, Decimal("690")), (75000, Decimal("1025")), (None, Decimal("1250"))],
    "TG": [(15000, Decimal("0")), (20000, Decimal("150")), (None, Decimal("200"))],
    "AP": [(15000, Decimal("0")), (20000, Decimal("150")), (None, Decimal("200"))],
    "GJ": [(12000, Decimal("0")), (None, Decimal("200"))],
    "MP": [(18750, Decimal("0")), (25000, Decimal("125")), (33333, Decimal("167")),
           (None, Decimal("208"))],
}
PT_ANNUAL_CAP = Decimal("2500")  # constitutional cap, for reference


def professional_tax(monthly_gross, state):
    """Monthly professional tax for a state code (e.g. 'KA'). Unknown or
    no-PT states return 0."""
    slabs = PT_STATES.get((state or "").upper())
    if not slabs:
        return _money(0)
    gross = Decimal(monthly_gross)
    for upper, tax in slabs:
        if upper is None or gross <= Decimal(upper):
            return _money(tax)
    return _money(0)


# --- Income tax / TDS (s.192) ---------------------------------------------------
CESS_RATE = Decimal("0.04")  # Health & Education cess on tax

TAX_REGIMES = {
    # New regime, FY 2025-26 (default): higher slabs, 75k standard deduction,
    # full rebate (s.87A) up to 12,00,000 taxable income (rebate capped 60,000).
    "new": {
        "standard_deduction": Decimal("75000"),
        "slabs": [(400000, Decimal("0")), (800000, Decimal("0.05")),
                  (1200000, Decimal("0.10")), (1600000, Decimal("0.15")),
                  (2000000, Decimal("0.20")), (2400000, Decimal("0.25")),
                  (None, Decimal("0.30"))],
        "rebate_limit": Decimal("1200000"),
        "rebate_cap": Decimal("60000"),
        "allows_chapter_via": False,
    },
    # Old regime, FY 2025-26: 50k standard deduction, rebate up to 5,00,000
    # taxable (max 12,500), Chapter VI-A deductions (80C etc.) allowed.
    "old": {
        "standard_deduction": Decimal("50000"),
        "slabs": [(250000, Decimal("0")), (500000, Decimal("0.05")),
                  (1000000, Decimal("0.20")), (None, Decimal("0.30"))],
        "rebate_limit": Decimal("500000"),
        "rebate_cap": Decimal("12500"),
        "allows_chapter_via": True,
    },
}


def _slab_tax(taxable, slabs):
    tax = Decimal("0")
    lower = Decimal("0")
    for upper, rate in slabs:
        cap = Decimal(upper) if upper is not None else None
        if cap is None:
            tax += (taxable - lower) * rate if taxable > lower else Decimal("0")
            break
        if taxable > cap:
            tax += (cap - lower) * rate
            lower = cap
        else:
            if taxable > lower:
                tax += (taxable - lower) * rate
            break
    return tax


def income_tax_annual(annual_gross, *, regime="new", chapter_via=Decimal("0")):
    """Annual income tax (incl. 4% cess) on salary income.

    ``annual_gross`` is gross salary for the year. Standard deduction is applied
    automatically; ``chapter_via`` (80C/80D ... ) is honoured only in the old
    regime. Returns a dict with the taxable income, tax before/after rebate and
    the final liability.
    """
    cfg = TAX_REGIMES[regime]
    annual_gross = Decimal(annual_gross)
    deductions = cfg["standard_deduction"]
    if cfg["allows_chapter_via"]:
        deductions += Decimal(chapter_via)
    taxable = max(annual_gross - deductions, Decimal("0"))
    tax = _slab_tax(taxable, cfg["slabs"])
    rebate = Decimal("0")
    if taxable <= cfg["rebate_limit"]:
        rebate = min(tax, cfg["rebate_cap"])
    tax_after_rebate = max(tax - rebate, Decimal("0"))
    cess = tax_after_rebate * CESS_RATE
    total = tax_after_rebate + cess
    return {"taxable_income": _money(taxable), "tax_before_rebate": _money(tax),
            "rebate": _money(rebate), "cess": _money(cess), "total_tax": _money(total)}


# --- EPFO challan account heads -------------------------------------------------
EPF_ADMIN_RATE = Decimal("0.005")   # A/c 2 (administration), min 500/establishment/month
EPF_ADMIN_MIN = Decimal("500")
EDLI_RATE = Decimal("0.005")        # A/c 21 (EDLI insurance), on wages capped at the ceiling


def epf_admin_charges(pf_wages_total):
    """EPF administration charges (A/c 2): 0.5% of total PF wages, min ₹500."""
    pf_wages_total = Decimal(pf_wages_total)
    if pf_wages_total <= 0:
        return _money(0)
    return _money(max((pf_wages_total * EPF_ADMIN_RATE), EPF_ADMIN_MIN))


def edli_charges(pf_wages_total):
    """EDLI contribution (A/c 21): 0.5% of PF wages (already ceiling-capped)."""
    return _money(Decimal(pf_wages_total) * EDLI_RATE)


# --- Form 16 (annual salary tax computation) ------------------------------------
CHAPTER_80C_CAP = Decimal("150000")


def form16_tax(gross_annual, *, regime="new", pf_annual=Decimal("0"),
               professional_tax=Decimal("0"), other_80c=Decimal("0"),
               other_chapter_via=Decimal("0")):
    """Full annual salary-tax computation for a Form 16, with line items.

    New regime: only the standard deduction is allowed. Old regime: standard
    deduction, professional tax u/s 16(iii), and Chapter VI-A (80C — employee PF
    plus other declared investments, capped ₹1.5L — and other heads like 80D).
    """
    cfg = TAX_REGIMES[regime]
    gross_annual = Decimal(gross_annual)
    std = cfg["standard_deduction"]
    if regime == "old":
        pt = Decimal(professional_tax)
        c80 = min(Decimal(pf_annual) + Decimal(other_80c), CHAPTER_80C_CAP)
        other = Decimal(other_chapter_via)
    else:
        pt = c80 = other = Decimal("0")
    taxable = max(gross_annual - std - pt - c80 - other, Decimal("0"))
    tax = _slab_tax(taxable, cfg["slabs"])
    rebate = min(tax, cfg["rebate_cap"]) if taxable <= cfg["rebate_limit"] else Decimal("0")
    tax_after = max(tax - rebate, Decimal("0"))
    cess = tax_after * CESS_RATE
    return {"gross": _money(gross_annual), "standard_deduction": _money(std),
            "professional_tax": _money(pt), "chapter_80c": _money(c80),
            "other_deductions": _money(other), "taxable_income": _money(taxable),
            "tax_before_rebate": _money(tax), "rebate": _money(rebate),
            "cess": _money(cess), "total_tax": _money(tax_after + cess)}


def monthly_tds(monthly_gross, *, regime="new", chapter_via=Decimal("0"), months_remaining=12):
    """Estimated monthly TDS: project the month's gross across the year, compute
    the annual liability, and spread it over the remaining months. A pragmatic
    s.192 estimate — reconcile with the employee's investment proofs at year end."""
    monthly_gross = Decimal(monthly_gross)
    annual = monthly_gross * 12
    liability = income_tax_annual(annual, regime=regime, chapter_via=chapter_via)["total_tax"]
    months = max(int(months_remaining), 1)
    return _money(liability / months)
