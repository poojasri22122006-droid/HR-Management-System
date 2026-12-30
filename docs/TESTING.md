# Testing

## Running the suite

```bash
pip install -r requirements-dev.txt
python manage.py test --settings=hrms.test_settings
```

`hrms.test_settings` quietens logging and uses a fast password hasher. Against
MySQL:

```bash
DB_ENGINE=mysql DB_NAME=hrms_db DB_USER=root DB_PASSWORD=... \
  python manage.py test --settings=hrms.test_settings
```

Faster, in parallel:
```bash
python manage.py test --settings=hrms.test_settings --parallel auto
```

## Coverage

```bash
coverage run --source=core,hrms manage.py test --settings=hrms.test_settings
coverage report --omit='*/tests/*,*/migrations/*'
```

Current: **175 tests, 91% line coverage**, green on SQLite and MySQL.

## What's covered

| File | Area |
|---|---|
| `core/tests/test_records.py` | CRUD, search/filter/export, employee lifecycle, duplicates (case-insensitive), attendance & employment-date rules, dashboard counts, payroll calculation/locking/monthly run, payslip privacy, demo seeding |
| `core/tests/test_leave.py` | Leave workflow, balances, weekends/holidays, overlap, approver rules (never self), attendance reconciliation, cancellation, portal, check-in/out, manager team |
| `core/tests/test_security.py` | Full role→permission matrix, authentication required, profile/salary privacy, separation of duties, admin can't bypass rules, lockout (incl. forged `X-Forwarded-For`), CSRF, open-redirect, leaver sessions, invitations, MFA enrolment/gating/throttling, security headers, no inline JS/CSS, output escaping, audit completeness & append-only, upgrade migration |
| `core/tests/test_product.py` | Leave accrual/carry-forward/half-day, salary components & payslip totals, document upload validation, announcements, checklists, attendance regularisation, reports & REST API scoping |
| `core/tests/test_ats.py` | Recruiting pipeline stage moves, interview feedback, candidate access scoping (hiring-manager vs recruiter), duplicate-application guard, and the hire → employee + onboarding flow |
| `core/tests/test_performance.py` | Review-cycle launch (self + manager reviews, idempotent), submit/acknowledge flow, rating-required and closed-cycle guards, self/manager edit scoping, goals progress→status, and manager visibility of reports' goals |
| `core/tests/test_tenancy.py` | Multi-tenant isolation: per-tenant querysets, write stamping, per-org uniqueness, cross-tenant HTTP access returns 404/hidden, middleware org resolution, and atomic workspace signup |
| `core/tests/test_billing.py` | Subscription lifecycle (subscribe/invoice, free-plan no-charge), seat usage & limits, owner-only billing access, checkout, cancel, and the seat-limit block on adding an employee |
| `core/tests/test_payroll_india.py` | Hand-verified statutory maths: PF (EPF/EPS, ceiling), ESI (threshold & rupee rounding), professional tax (state slabs), income tax & TDS (new/old regime, rebate, cess) |
| `core/tests/test_payroll_statutory.py` | Engine ↔ models integration: statutory frozen on payslips, net pay nets off deductions, profile-driven PT/regime, PF toggle, compliance register totals & access |
| `core/tests/test_payroll_filings.py` | Challan account-head aggregation (PF A/c 1/10/2/21, ESI, TDS), org scoping, Form 16 annual aggregation & quarterly split, filings page + challan/Form 16 PDF downloads with permission checks |

Each of the ten defects from the original prototype
([`BUGFIXES.md`](BUGFIXES.md)) has at least one regression test.

## Static analysis & dependency checks (also in CI)

```bash
ruff check .                                   # lint + import order + security lint
bandit -q -r core hrms -x core/tests          # static security analysis
pip-audit -r requirements.txt                 # known-vulnerable dependencies
python manage.py makemigrations --check --dry-run
DJANGO_ENV=production DJANGO_SECRET_KEY=... DJANGO_ALLOWED_HOSTS=ci \
  python manage.py check --deploy             # production configuration
```

## Continuous integration

`.github/workflows/ci.yml` runs on every push and PR:

1. **quality** — ruff, bandit, pip-audit, migration check, deploy check.
2. **test** — the suite on a matrix of **SQLite and MySQL 8.4**, with a 90%
   coverage floor.
3. **image** — builds the Docker image.

Dependabot keeps pip, GitHub Actions and Docker dependencies current.

## Re-running the penetration test

The authenticated black-box harness used in the security assessment is
reproducible: start the app locally and run `/vapt/attack.py` (see
[`SECURITY_AUDIT.md`](SECURITY_AUDIT.md)). It only targets `127.0.0.1`.
