# Architecture & system design

## 1. Overview

PeopleHub is a server-rendered Django application. It favours a small, auditable
codebase with the security and correctness guarantees enforced at the lowest
possible layer (the database and model), rather than spread across views.

```
                         ┌──────────────────────────────────────────┐
     Browser ── HTTPS ──▶│ nginx                                     │
                         │  • TLS 1.2/1.3 termination                │
                         │  • HTTP→HTTPS redirect                    │
                         │  • per-IP rate limiting (login & general) │
                         └───────────────────┬──────────────────────┘
                                             │ HTTP (private network)
                         ┌───────────────────▼──────────────────────┐
                         │ gunicorn  (WSGI, multiple workers)        │
                         │  ┌────────────────────────────────────┐  │
                         │  │ Django middleware stack            │  │
                         │  │  request-id · security headers ·   │  │
                         │  │  sessions · CSRF · auth · OTP/MFA · │  │
                         │  │  axes (lockout)                    │  │
                         │  ├────────────────────────────────────┤  │
                         │  │ Views  (thin: authz + forms)       │  │
                         │  │ Services (business ops, atomic)    │  │
                         │  │ Policies (object-level access)     │  │
                         │  │ Models (validation + constraints)  │  │
                         │  │ Audit (signals → append-only log)  │  │
                         │  └────────────────────────────────────┘  │
                         └───────────────────┬──────────────────────┘
                                             │ TLS-capable driver
                         ┌───────────────────▼──────────────────────┐
                         │ MySQL 8  (utf8mb4, STRICT mode)           │
                         └──────────────────────────────────────────┘
      Static files are served by WhiteNoise from within gunicorn
      (compressed, hashed, immutable) — no separate static host needed.
```

## 2. Layers and responsibilities

The code is deliberately split so each concern has one home. When you ask "where
is X enforced?", there is a single answer.

| Layer | Module(s) | Responsibility |
|---|---|---|
| **Middleware** | `core/middleware.py` | Request ID, real client IP from trusted proxies, security headers/CSP, MFA gate |
| **URLs** | `hrms/urls.py`, `core/urls.py` | Routing; single sign-in path |
| **Views** | `core/views/` | Authentication required, role checks, form handling, rendering. Intentionally thin |
| **Policies** | `core/policies.py` | Every *object-level* access decision (ownership, reporting line, separation of duties) |
| **Roles** | `core/roles.py` | Role→permission mapping, as Django groups, created after migrate |
| **Services** | `core/services.py` | Business operations (approve leave, run payroll, invite). Transactional, row-locked |
| **Forms** | `core/forms.py` | Input shaping and widget/UX concerns |
| **Models** | `core/models.py` | Data shape, `clean()` validation, and DB constraints — the last line of defence |
| **Audit** | `core/audit.py` | Signal handlers that record every write and auth event |
| **Settings** | `hrms/settings.py`, `hrms/env.py` | Environment-driven, fail-safe configuration |

### Why validation lives in the model

Business rules (no future attendance, paid payroll is immutable, net pay ≥ 0,
unique employee/day) are enforced in `Model.clean()` **and** as database
constraints. That means they hold no matter how a record is created — a view, the
Django admin, a management command, a shell, or the demo seeder — and they hold
even under concurrent requests, because the final guarantee is a `CHECK` or
`UNIQUE` constraint in MySQL.

### Why there is a service layer

Operations that span multiple rows or must not interleave (approving leave while
attendance is edited, two people paying the same payroll, submitting overlapping
leave) are implemented in `core/services.py`. Each runs inside a transaction and
takes a `SELECT ... FOR UPDATE` row lock on the records it decides on, so the
check-then-write is atomic. Views call services; they don't reimplement rules.

## 3. Request lifecycle

1. nginx terminates TLS, applies rate limits, forwards over the private network
   with a trustworthy `X-Forwarded-For`.
2. `RequestContextMiddleware` assigns a request ID and resolves the real client
   IP (only trusting as many proxy hops as `TRUSTED_PROXY_COUNT`).
3. Django authenticates the session; `axes` has already vetted the login.
4. `MFAMiddleware` holds un-verified privileged users at the TOTP step.
5. The view checks the role permission and, via `policies`, the object-level
   rule, then calls a service or renders.
6. `ATOMIC_REQUESTS` wraps the whole request in one transaction; any exception
   rolls it back, so a half-finished change can never persist.
7. Model `save()`/`delete()` fire signals that `core/audit.py` turns into an
   append-only `AuditLog` row and a structured log line.
8. Response middleware attaches the CSP and security headers.

## 4. Separation of duties (the core design idea)

A single "is this an admin?" flag is the root of most of the original
prototype's problems. PeopleHub instead answers three independent questions for
every sensitive action:

1. **Role** — does the account's group grant this permission? (`core/roles.py`)
2. **Relationship** — is this the subject's own record, or their manager's?
   (`core/policies.py`)
3. **Conflict of interest** — would this let someone act on their own
   leave/pay/profile? If so, deny — even for HR Admins. Only the system owner
   (superuser) is exempt, and only for break-glass fixes, which are audited.

## 5. Configuration & environments

`hrms/settings.py` reads everything from environment variables through small
typed helpers (`hrms/env.py`). The design is **fail-safe**:

- The app is in **production** mode unless `DJANGO_ENV=development`. WSGI/ASGI
  never set that default, so a real deployment can't accidentally run with DEBUG.
- In production, missing `SECRET_KEY` / `ALLOWED_HOSTS` is a startup error, not a
  silent insecure default; `DEBUG` cannot be turned on.
- Secrets never live in the repo. `.env` is gitignored; `.env.example` documents
  the keys.

## 6. Observability

- **Structured JSON logs** on stdout in production (plain text in dev), each line
  carrying the request ID, so app logs and audit entries correlate.
- **Health endpoints**: `/healthz/` (process up) and `/readyz/` (database
  reachable) for load balancers and orchestrators.
- The **audit log** is both a security control and an operational history.

## 7. How this scales

The app is **stateless** between requests — sessions live in the database, so
you can run many gunicorn workers and many application containers behind nginx
or any load balancer with no stickiness required.

- **Vertical:** increase gunicorn workers/threads (`--workers`, `--threads`).
- **Horizontal:** run N identical web containers; point them at one MySQL
  (with read replicas if needed) and a shared session store.
- **Database:** connection pooling via `CONN_MAX_AGE`; queries use
  `select_related` to avoid N+1; lists are paginated and indexed.
- **Static:** WhiteNoise serves hashed, immutable, compressed assets; put a CDN
  in front if traffic warrants.
- **Next steps for very large scale** (documented, not yet implemented): move
  sessions/cache to Redis, move email/notifications to a task queue (Celery),
  and add a read replica for reporting/exports.

## 8. Technology choices and trade-offs

| Choice | Why | Trade-off |
|---|---|---|
| Server-rendered Django | Small surface, batteries-included security, fast to audit | Less rich client interactivity than an SPA |
| MySQL | Required by the brief; mature, strong constraints | — |
| Model + DB-level rules | Correct under concurrency and any entry point | Some logic duplicated in `clean()` and constraints (intentional) |
| Groups/permissions for roles | Standard, admin-editable, no custom tables | Coarser than full ABAC |
| WhiteNoise | No extra static infra | Not a CDN (add one if needed) |
| Monolith | Right size for this domain | Would split services only at much larger scale |

---

## Design system

The UI is a single, token-driven design system in one stylesheet, with light and
dark themes set by CSS custom properties on `[data-theme]`. Type is **self-hosted**
(Inter for UI, Space Grotesk for display headings and figures) so there is no
third-party font request. All styling lives in `style.css` and all behaviour in
self-hosted JS: a strict Content-Security-Policy forbids inline styles and
scripts, and a test (`test_pages_have_no_inline_code`) enforces it. Charts and
icons are server-rendered SVG (`core/templatetags/ui.py`), so no client chart
library is shipped.

## India payroll engine

Statutory payroll (PF, ESI, professional tax, TDS) is a **pure function layer**
(`core/payroll_india.py`): Decimal maths with no models or I/O, so it is unit-tested
directly against the statute. A thin service (`services_payroll.py`) reads the
employee's `PayrollProfile`, calls the engine, and freezes the result onto the
payslip as `PayrollStatutory`. This keeps the regulated maths isolated, auditable
and swappable per financial year. A second pure layer (`services_filings.py`)
aggregates the frozen `PayrollStatutory` rows into monthly challans and annual
Form 16 data; PDFs are rendered with reportlab. See
[`INDIA_PAYROLL.md`](INDIA_PAYROLL.md) and [`PAYROLL_FILINGS.md`](PAYROLL_FILINGS.md).

## Multi-tenancy

PeopleHub is a shared-database, shared-schema multi-tenant app. `Organization` is
the tenant and `Membership` maps each user to one. Isolation is layered:

1. **Request** — `TenantMiddleware` resolves the current organization from the
   user's membership and publishes it on a thread-local (restored after the
   request; superusers without a membership stay unscoped).
2. **Query** — tenant-owned models inherit `TenantOwned`, whose manager filters
   to the current organization automatically; `all_objects` is the unscoped
   escape hatch and the declared `base_manager_name`.
3. **Write** — a `pre_save` signal stamps the tenant onto new rows, inheriting
   from the row's parent when no request tenant is set, so nothing is ever filed
   under the wrong tenant.

Globally-unique fields became unique per organization via composite constraints.
Full design and the isolation test matrix are in [`MULTITENANCY.md`](MULTITENANCY.md).

## Product modules (expansion)

The product layer is organised as additional, self-contained modules that reuse
the same service/policy/audit spine:

- **`core/models_hr.py`** — documents, pay components & salary structure,
  announcements, notifications, checklist templates & instances, attendance
  regularizations. Imported into `core.models` so the app label and migrations
  are unchanged.
- **`core/services_hr.py`** — transactional operations for these modules
  (notifications, component snapshots, checklist assignment/completion,
  regularization submit/decide, announcement posting) plus HR-admin alerting.
- **`core/views/workflow.py`** — reports/analytics, directory, org chart,
  checklists, regularizations, notifications, announcements feed, documents and
  the global search redirect.
- **`core/pdf.py`** — payslip PDF generation with ReportLab (pure Python, no
  system libraries).
- **`core/api.py`** — a Django REST Framework router with read-only, token-
  authenticated, role-scoped viewsets (`docs/API.md`).
- **`core/templatetags/ui.py`** — inline SVG icons and server-rendered SVG
  charts, so the strict CSP needs no icon font or chart script. Dynamic text in
  charts is HTML-escaped before `mark_safe`.
- **`core/models_perf.py` / `core/services_perf.py` / `core/views/perf.py`** — the
  performance module: review cycles, goals and self/manager reviews. Launching a
  cycle is a transactional service that creates the per-employee reviews and
  notifies people; submit/acknowledge are guarded transitions. Scoping lives in
  `policies.py` (`can_edit_review`, `can_acknowledge_review`, reusing the existing
  `is_manager_of`), so self/manager/HR each see exactly what they should.
- **`core/models_ats.py` / `core/services_ats.py` / `core/views/ats.py`** — the
  recruiting module: job postings, candidates, applications (a stage pipeline),
  interviews and notes. Stage transitions and the hire flow are transactional
  services (`select_for_update`) that emit audit entries and notifications. The
  **hire** service reaches back into HR — it creates the `Employee`, marks the
  job filled, and assigns the onboarding checklist — so recruiting and HR share
  one data model rather than being bolted on. Access is scoped in `policies.py`:
  recruiters see everything, a hiring manager sees only their own job's pipeline.

Charts are computed in the reports view and rendered as SVG in templates; there
is no client-side charting dependency. The light/dark theme is a set of CSS
custom properties toggled by a small self-hosted script (`static/core/theme.js`)
that sets `data-theme` before paint to avoid a flash.
