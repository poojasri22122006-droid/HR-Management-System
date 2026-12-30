# Roadmap

This release turns the core HR system into a full HR product. The guiding
principle is **depth over breadth**: ship a coherent set of features that each
work end-to-end, rather than many shallow ones.

## Delivered in this release

### People & self-service
- Company **directory** (open to all staff) and a reporting **org chart**.
- **Announcements** with a company-wide feed and dashboard surfacing.
- In-app **notification centre** with unread counts and "mark all read".

### Time & leave
- **Half-day leave** and leave that **accrues monthly** with configurable
  **carry-forward** caps and pro-rating for mid-year joiners.
- **Attendance-correction requests**: an employee asks to add or fix a past
  day; a manager or HR approves, which writes the attendance record.

### Payroll
- Reusable **salary components** (earnings/deductions such as HRA, PF, tax) and
  a per-employee **salary structure**, snapshotted onto each payslip.
- Gross/net breakdown and a generated **PDF payslip**.

### Lifecycle & records
- **Onboarding / offboarding checklists** from reusable templates, with
  per-item completion tracking and progress.
- **Employee documents**: upload contracts, ID proofs and certificates with
  per-document visibility and access-controlled download.

### India payroll compliance
- A pure, unit-tested statutory engine: Provident Fund (EPF/EPS), ESI, professional
  tax (state slabs) and TDS (new & old regime, FY 2025-26).
- Per-employee statutory profiles (PAN/UAN, regime, PT state), statutory lines on
  every payslip (screen + PDF), and a monthly compliance register. See
  [`INDIA_PAYROLL.md`](INDIA_PAYROLL.md).

### Payroll filings
- Monthly statutory challans (EPFO ECR account heads, ESIC, professional tax, TDS
  ITNS 281) and annual **Form 16** Part B TDS certificates as PDFs. See
  [`PAYROLL_FILINGS.md`](PAYROLL_FILINGS.md).

### Billing & subscriptions
- Free / Growth / Enterprise plans (INR) with a pluggable payment gateway
  (Razorpay-ready; a manual gateway makes the flow work with no keys).
- Subscribe / change / cancel, paid invoices, and **seat limits** enforced on
  employee creation. Owner-only billing area. See [`BILLING.md`](BILLING.md).

### Multi-tenancy (SaaS foundation)
- **Shared-database multi-tenancy**: an `Organization` (tenant) with a tenant key
  on every row, automatic per-request query scoping, and per-tenant uniqueness.
- **Self-serve workspace signup** that provisions an organization, its owner (an
  HR Admin) and their membership atomically.
- Hard isolation enforced at three layers (request, queryset, write) and proven
  by tests — see [`MULTITENANCY.md`](MULTITENANCY.md).

### Performance management
- **Review cycles** (self-review and manager-review due dates) that, once
  launched, open a self review for every active employee and a manager review
  for everyone with a manager.
- A **rating scale** (needs improvement → outstanding), structured strengths /
  areas-to-improve / comments, a **submit → acknowledge** flow, and a
  per-cycle completion and average-rating overview.
- **Goals / OKRs** with weight, progress and status; employees manage their own,
  managers see their reports'. Goals surface alongside the review.

### Recruiting (Applicant Tracking)
- **Job postings** with department, hiring manager, employment type, openings and
  lifecycle status (draft → open → filled/closed).
- A **candidate pipeline** board (applied → screening → interview → offer →
  hired/rejected/withdrawn) with per-candidate ratings and notes.
- **Interview scheduling** and structured **feedback / scorecards** with a
  hire-recommendation scale.
- **Hire → employee**: hiring a candidate creates the employee record, marks the
  job filled, and starts their onboarding checklist automatically.
- A dedicated **Recruiter** role, plus scoped access so a hiring manager sees only
  their own job's pipeline.

### Insight & integration
- **Reports dashboard**: headcount trend, attrition, average tenure, leave
  utilisation, attendance mix and payroll cost by department — rendered as
  server-side SVG (no third-party chart scripts, strict CSP intact).
- Read-only, token-authenticated **REST API** that respects role scoping.

### Experience & security
- A refreshed, responsive **design system** with a built-in **light/dark theme**.
- Sensitive-event **alerting** to HR admins (role changes, bulk export, MFA
  removal) layered on the existing append-only audit log.

Every item above ships with automated tests and runs on both SQLite and MySQL.

## Planned next (larger subsystems)

These are genuine modules, each worth its own focused branch rather than a
half-built inclusion here:

1. **Single sign-on (SSO)** — SAML / OIDC ("Sign in with Google/Microsoft") and
   WebAuthn passkeys as a stronger second factor, ideally per-tenant.
2. **Live payments** — wire the Razorpay gateway stub to real checkout and
   webhooks, plus dunning for failed renewals.
3. **e-TDS returns & Part A** — 24Q quarterly returns and TRACES-sourced Form 16
   Part A on top of the challans and Form 16 Part B already shipped.

> Applicant tracking (ATS), performance management, multi-tenancy, billing,
> India payroll compliance and payroll filings (Form 16 + challans) were on this
> list and have now shipped — see the matching sections under "Delivered" above.

## Also under consideration

- Shift/roster scheduling and timesheets.
- Background jobs (Celery + Redis) for email, PDF and scheduled reports.
- Internationalisation beyond the current currency/locale configuration.
- Scheduled exports and a data-retention / erasure workflow.
