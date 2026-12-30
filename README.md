# PeopleHub — HR Management System

PeopleHub is a **multi-tenant** HR management platform built with Django and
MySQL: many companies run in one deployment, each in its own isolated workspace.
It manages employees, departments, attendance, leave, payroll, recruiting,
performance and employee self-service, with the access control, auditability and
operational hardening expected of a production HR product.

> **Status:** reference / educational product build. It is secure by design and
> covered by automated tests and a penetration test (see
> [`docs/SECURITY_AUDIT.md`](docs/SECURITY_AUDIT.md)), but you should run your own
> independent security review and load testing before holding real employee data.

---

## Highlights

- **Multi-tenant SaaS** — shared-database tenancy with a tenant key on every row,
  automatic per-request query scoping, per-tenant uniqueness, and self-serve
  workspace signup. Isolation is proven by tests ([`docs/MULTITENANCY.md`](docs/MULTITENANCY.md)).
- **Billing & subscriptions** — Free/Growth/Enterprise plans in INR, a pluggable
  payment gateway (Razorpay-ready; a manual gateway works with no keys), paid
  invoices, seat limits and owner-only billing ([`docs/BILLING.md`](docs/BILLING.md)).
- **India payroll compliance** — a pure, unit-tested statutory engine for PF (EPF/EPS),
  ESI, professional tax and TDS (new & old regime, FY 2025-26), surfaced on payslips
  and a monthly compliance register ([`docs/INDIA_PAYROLL.md`](docs/INDIA_PAYROLL.md)).
- **Payroll filings** — monthly statutory challans (EPFO ECR account heads, ESIC, PT,
  TDS/ITNS 281) and annual **Form 16** TDS certificates as PDFs
  ([`docs/PAYROLL_FILINGS.md`](docs/PAYROLL_FILINGS.md)).
- **Premium, accessible UI** — a cohesive design system with self-hosted type
  (Inter + Space Grotesk), light/dark themes, server-rendered SVG charts and a
  strict Content-Security-Policy (no inline styles or scripts).

- **Role-based access control** — six distinct actor types, not one "admin".
- **Separation of duties** — nobody approves their own leave or processes their
  own pay; salary is a separate permission from the rest of HR.
- **Tamper-evident audit log** — every data and authentication event is recorded
  append-only, with field-level before/after values and the actor's IP.
- **Two-step sign-in (TOTP)** — required for anyone who can see other people's
  data; recovery codes included.
- **Defence in depth** — account lockout, strict Content-Security-Policy,
  HSTS, `__Host-` cookies, CSRF everywhere, per-request DB transactions.
- **Operational** — Docker/Compose stack (nginx + gunicorn + MySQL), health
  checks, structured JSON logs, CI on every push.
- **Full HR suite** — salary components & PDF payslips, employee documents,
  onboarding/offboarding checklists, company directory, org chart, announcements,
  an in-app notification centre and attendance-correction requests.
- **Recruiting (ATS)** — job postings, a drag-free candidate pipeline board,
  interview scheduling and scorecards, and a one-click **hire → employee** flow
  that also starts onboarding.
- **Performance** — review cycles with self & manager reviews, a rating scale and
  submit/acknowledge flow, plus goals/OKRs with progress tracking.
- **Analytics** — a reports dashboard (headcount trend, attrition, leave
  utilisation, attendance mix, payroll cost) rendered as server-side SVG, so the
  strict Content-Security-Policy needs no third-party chart scripts.
- **REST API** — read-only, token-authenticated endpoints that respect the same
  role scoping as the web app (see [`docs/API.md`](docs/API.md)).
- **Polished UI** — a responsive design system with a built-in light/dark theme.

---

## Screens

| Pricing & plans | Dashboard | Billing & seats |
|---|---|---|
| ![Pricing](docs/images/pricing.png) | ![Dashboard](docs/images/dashboard.png) | ![Billing](docs/images/billing.png) |

| Statutory compliance register | Payslip (India statutory) | Employee statutory setup |
|---|---|---|
| ![Compliance](docs/images/payroll-compliance.png) | ![Payslip](docs/images/payslip.png) | ![Statutory](docs/images/payroll-statutory.png) |

| Payroll filings (challans + Form 16) | Form 16 certificate (PDF) |
|---|---|
| ![Filings](docs/images/payroll-filings.png) | ![Form 16](docs/images/form16.png) |

| Workspace signup | Reports & analytics | Employee profile |
|---|---|---|
| ![Signup](docs/images/signup.png) | ![Reports](docs/images/reports.png) | ![Profile](docs/images/employee-profile.png) |

| Recruiting pipeline | Candidate scorecard | Org chart |
|---|---|---|
| ![Pipeline](docs/images/ats-pipeline.png) | ![Candidate](docs/images/ats-application.png) | ![Org chart](docs/images/org-chart.png) |

| Performance cycle | Review & goals | Onboarding |
|---|---|---|
| ![Performance](docs/images/perf-cycle.png) | ![Review](docs/images/perf-review.png) | ![Onboarding](docs/images/onboarding.png) |

| Directory | Payslip | Dark mode |
|---|---|---|
| ![Directory](docs/images/directory.png) | ![Payslip](docs/images/payslip.png) | ![Dark](docs/images/dashboard-dark.png) |

| Sign in | | |
|---|---|---|
| ![Login](docs/images/login.png) | | |

See [`docs/FEATURES.md`](docs/FEATURES.md) for the full screen-by-screen tour,
including the directory, announcements, notifications and mobile views.

---

## Who can do what

| Role | Sees | Can do |
|---|---|---|
| **HR Admin** | Everything incl. salary & audit log | Full CRUD on all HR data, approve leave, run payroll |
| **HR Officer** | People, attendance, leave (no pay) | Manage attendance & leave, approve leave |
| **Payroll Officer** | People & salary | Record and pay payroll only |
| **Auditor** | Everything, read-only | View and export; change nothing |
| **Manager** | Their own reports | Approve their team's leave, see their attendance |
| **Employee** | Only themselves | Check in/out, request leave, fix attendance, view own documents & payslips |

Roles are Django groups, created automatically after migration and editable in
the admin. Full matrix and rationale: [`docs/SECURITY.md`](docs/SECURITY.md).

---

## Quick start (local demo, SQLite)

Requires Python 3.12+.

```bash
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt      # Windows: .venv\Scripts\python.exe
.venv/bin/python manage.py migrate
.venv/bin/python manage.py createsuperuser
.venv/bin/python manage.py seed_demo                      # optional fictional data
.venv/bin/python manage.py runserver
```

Open http://127.0.0.1:8000/ and sign in. Windows users can double-click
`start_demo.bat` instead.

> `manage.py` runs in **development** mode (DEBUG on, MFA optional) so the demo
> is easy to run. A served app (gunicorn/uWSGI) always runs in **production**
> mode unless `DJANGO_ENV=development` is set — see below.

## Run with MySQL / in production

The app reads all configuration from the environment. Copy `.env.example` to
`.env` and fill it in. Full instructions, including the Docker Compose stack
(nginx + TLS, gunicorn, MySQL), are in [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

```bash
cp .env.example .env      # then edit
docker compose up -d --build
```

---

## Documentation

| Document | What's in it |
|---|---|
| [`docs/FEATURES.md`](docs/FEATURES.md) | Full feature tour with every screen |
| [`docs/MULTITENANCY.md`](docs/MULTITENANCY.md) | How shared-DB multi-tenancy & isolation work |
| [`docs/BILLING.md`](docs/BILLING.md) | Plans, the pluggable gateway, invoices & seat limits |
| [`docs/INDIA_PAYROLL.md`](docs/INDIA_PAYROLL.md) | The PF/ESI/PT/TDS statutory engine & compliance register |
| [`docs/PAYROLL_FILINGS.md`](docs/PAYROLL_FILINGS.md) | Monthly challans & annual Form 16 TDS certificates |
| [`docs/API.md`](docs/API.md) | REST API: authentication, endpoints, scoping |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | What is built and what is planned next |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | System design, layers, request flow, how it scales |
| [`docs/DATABASE.md`](docs/DATABASE.md) | Data model, ER diagram, constraints, migrations |
| [`docs/SECURITY.md`](docs/SECURITY.md) | Access-control model, controls, threat model |
| [`docs/SECURITY_AUDIT.md`](docs/SECURITY_AUDIT.md) | Penetration-test report (VAPT) |
| [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | Configuration, Docker, operating the service |
| [`docs/TESTING.md`](docs/TESTING.md) | How to run and read the test suite |
| [`docs/BUGFIXES.md`](docs/BUGFIXES.md) | The defects fixed from the original prototype |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | Local setup, coding standards, CI gates |

---

## Technology

Django 5.2 · MySQL 8 (SQLite for local demo) · gunicorn · nginx · WhiteNoise ·
django-axes (lockout) · django-otp (TOTP MFA) · Docker · GitHub Actions.

## Tech at a glance

- **~7,300 lines** of application code, **175 automated tests**, **91% coverage**,
  passing on both SQLite and MySQL.
- CI runs `ruff`, `bandit`, `pip-audit`, Django deploy checks and the full test
  matrix on every push.
