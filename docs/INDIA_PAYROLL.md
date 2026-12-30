# India payroll compliance

PeopleHub computes the statutory deductions an Indian employer must withhold and
contribute each month: **Provident Fund (EPF/EPS), ESI, Professional Tax and TDS**.
The maths lives in a pure, independently-tested engine; the rest of the app stores
and displays what it returns.

## The engine (`core/payroll_india.py`)

Pure functions over `Decimal` — no models, no I/O — so every figure is unit-tested
against the statute (`tests/test_payroll_india.py`). Rates, ceilings and slabs are
constants at the top of the module, so a new financial year is a data change. The
figures reflect **FY 2025-26 (AY 2026-27)**.

| Component | Rule |
|---|---|
| **Provident Fund** | 12% employee + 12% employer on Basic (+DA), capped at the ₹15,000 wage ceiling by default. Employer's share splits into EPS (8.33%, max ₹1,250) and EPF (balance). |
| **ESI** | Applies when monthly gross ≤ ₹21,000: 0.75% employee + 3.25% employer, each rounded up to the rupee. |
| **Professional Tax** | State slabs for the states that levy it (KA, MH, WB, TN, TG, AP, GJ, MP). Other states return ₹0. |
| **TDS (s.192)** | Annual liability under the **new** or **old** regime — slabs, standard deduction, s.87A rebate and 4% cess — projected from the month's gross and spread over the remaining months. The old regime also honours Chapter VI-A (80C etc.). |

## Per-employee setup (`PayrollProfile`)

Each employee has a statutory profile: PAN, UAN, PF/ESI numbers, tax regime,
professional-tax state, whether PF is enabled and capped at the ceiling, and any
declared Chapter VI-A deductions. HR edits it from the employee's profile page.

## On every payslip (`PayrollStatutory`)

When payroll is generated (or a payslip is created or edited), `finalize_payroll`
freezes the statutory breakdown onto the payslip: employee deductions (PF/ESI/PT/TDS),
employer contributions (EPF/EPS/ESI) and the month's cost-to-company. Net pay nets
off the employee-side statutory deductions. The payslip — on screen and in the PDF —
shows all of it.

## Compliance register

`/payroll/compliance/` is the monthly statutory register: PF, ESI, PT and TDS totals
across the workforce, with a per-employee breakdown — the figures an employer needs to
remit to EPFO, ESIC, the state and the income-tax department.

## Honest limitations

TDS is an **estimate** under s.192 (projected annual income ÷ remaining months);
it must be reconciled with each employee's investment declarations and proofs at
year end. The engine does not file returns or generate challans/Form 16, and the
rates should be checked against the latest notifications before real use.
