# Payroll filings — Form 16 & statutory challans

On top of the [statutory engine](INDIA_PAYROLL.md), PeopleHub produces the two
things an Indian employer actually files: the **monthly challans** it remits to
each authority, and the annual **Form 16** TDS certificate it issues to every
employee. Both are pure aggregation over the frozen `PayrollStatutory` rows —
no new persisted state — so a filing can be regenerated from the payslips at any
time.

## Monthly challans (`/payroll/filings/`)

For a chosen month the filings hub totals what must be remitted, split into the
heads each portal expects, and offers a one-page PDF summary:

| Challan | Heads |
|---|---|
| **Provident Fund** (EPFO ECR) | A/c 1 EPF (EE 12% + ER 3.67%), A/c 10 EPS (8.33%), A/c 2 administration (0.5%, min ₹500), A/c 21 EDLI (0.5%) |
| **ESI** (ESIC) | Employee 0.75% + employer 3.25% |
| **Professional tax** | Totalled per state |
| **TDS** (ITNS 281) | Tax deducted at source under s.192 |

## Form 16 — Part B (`/payroll/form16/<employee>/?fy=YYYY`)

A per-employee annual TDS certificate (PDF) for a financial year (Apr–Mar),
computed from that year's payslips:

- **Identification** — employee (PAN, UAN) and deductor.
- **Part B computation** — gross salary, standard deduction u/s 16(ia),
  professional tax u/s 16(iii), Chapter VI-A (80C incl. employee PF, capped
  ₹1.5L; plus declared deductions) — honouring the employee's regime — then tax,
  s.87A rebate, 4% cess and the total liability.
- **Reconciliation** — TDS actually deducted during the year, and the balance
  payable or refund due.
- **Quarterly summary** — TDS deposited per quarter (Part A is otherwise sourced
  from TRACES).

Because monthly TDS is a forward estimate (s.192), the annual Form 16 is where
over- or under-withholding surfaces as a balance or refund — exactly the
year-end reconciliation the certificate exists for.

## Limitations

These are working drafts of the filings, not a substitute for the government
portals: Part A of Form 16 (challan-wise deposit detail) comes from TRACES, and
the challans should be reconciled against EPFO/ESIC/bank records before
remittance. Figures follow FY 2025-26 rules; verify against the latest
notifications.
