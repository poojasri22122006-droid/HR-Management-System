# Data model

## Entity–relationship

```
         ┌────────────┐        ┌───────────────┐
         │ Department │1──────*│   Employee    │*──────┐ manager (self-FK)
         └────────────┘        │               │◀──────┘
                               │  user 0..1 ───┼───▶ auth.User (login)
                               └───┬───┬───┬───┘
                        attendance │   │   │ payroll
                           ┌───────┘   │   └────────┐
                           ▼           ▼            ▼
                    ┌────────────┐ ┌──────────┐ ┌──────────┐
                    │ Attendance │ │  Leave   │ │ Payroll  │
                    └────────────┘ │ Request  │ └──────────┘
                                   └──────────┘
   ┌─────────┐   ┌──────────┐                 ┌───────────────────┐
   │ Holiday │   │ AuditLog │ (append-only,   │ auth.Group = role │
   └─────────┘   └──────────┘  no FKs to data)└───────────────────┘
```

## Tenancy

Every tenant-owned table carries an `organization` foreign key (`AuditLog`'s is
nullable for system events). `Organization` is the tenant; `Membership` maps a
user to one. Globally-unique fields are unique **per organization** via composite
`UniqueConstraint(["organization", …])`. See [`MULTITENANCY.md`](MULTITENANCY.md).

| Table | Purpose | Notable constraints |
|---|---|---|
| `Organization` | A tenant (company workspace) | Unique `slug`; plan, country, currency, seats |
| `Membership` | Which organization a user acts within | One per user (OneToOne) |
| `Subscription` | A workspace's plan and lifecycle | One per organization (OneToOne); plan, status, seats, period |
| `Invoice` | A billing charge | Unique `number`; amount, currency, period, status |
| `PayrollProfile` | Per-employee statutory settings | OneToOne employee; PAN/UAN, regime, PT state, PF options |
| `PayrollStatutory` | Frozen statutory breakdown of a payslip | OneToOne payroll; PF/ESI/PT/TDS, employer contributions |

## Tables

### Department
`name` (unique), `description`. Referenced by Employee with `PROTECT`, so a
department in use can't be deleted.

### Employee
The core record. `employee_id` (unique), name, `email` (unique), phone,
`department`, `designation`, `manager` (self-FK), `joined_on`, `left_on`,
`monthly_salary`, `status` (active/inactive), and an optional one-to-one
`user` login.

- Self-referential `manager` enables the reporting line; a cycle is rejected.
- Linked foreign keys from HR data use `PROTECT`, so an employee with history
  can't be hard-deleted — they're deactivated instead (preserving records).
- `view_salary` is a **custom permission**, separating pay visibility from the
  rest of the employee record.

### Attendance
`employee`, `date`, `status`, `check_in`, `check_out`, `remarks`.
**Constraint:** `UNIQUE(employee, date)` — one record per person per day.

### LeaveRequest
`employee`, `leave_type`, `start_date`, `end_date`, `reason`, `status`
(pending/approved/rejected/cancelled), `submitted_at`, and who decided it and
when. **Constraint:** `CHECK(end_date >= start_date)`. Custom permission
`decide_leaverequest`.

### Payroll
`employee`, `month` (first of month), `basic_salary`, `allowances`,
`deductions`, `paid`, `paid_at`, `paid_by`.
**Constraints:** `UNIQUE(employee, month)` and
`CHECK(deductions <= basic_salary + allowances + 0.005)` — net pay can't be
negative. The half-paisa tolerance absorbs SQLite's float comparison without
ever hiding a real excess (amounts have two decimals).

### Holiday
`date` (unique), `name`. Excluded from leave-day counting.

### AuditLog
`created_at`, `actor_id`/`actor_name` (denormalised — it outlives the account),
`ip_address`, `request_id`, `action`, `object_type`, `object_id`,
`object_name`, and a JSON `changes` map of field → `[before, after]`.
- **No foreign keys to business data**, so history survives deletions.
- **Append-only**: enforced in Python (`save`/`delete`/`update`/`bulk_update`
  all raise) and only ever written by `core/audit.py`.

### Roles
Roles are `auth.Group` rows (HR Admin, HR Officer, Payroll Officer, Auditor),
created and granted their permissions by a `post_migrate` hook
(`core/roles.sync_roles`). It only sets permissions when a group has none, so an
administrator's later customisation is never overwritten.

## Integrity rules enforced at the database

| Rule | Mechanism |
|---|---|
| One attendance row per employee/day | `UNIQUE(employee, date)` |
| One payroll row per employee/month | `UNIQUE(employee, month)` |
| Leave end ≥ start | `CHECK` |
| Net pay ≥ 0 | `CHECK` |
| Unique department/employee_id/email | `UNIQUE` (+ case-insensitive check in `clean()`) |
| Department/employee with history can't vanish | FK `on_delete=PROTECT` |
| utf8mb4 + STRICT_TRANS_TABLES | MySQL `OPTIONS` |

## Migrations

- `0001_initial` — original schema.
- `0002_enterprise_hardening` — audit log, holidays, manager/left_on, check
  in/out, decision/payment metadata, revised constraints.
- `0003_existing_accounts` — **data migration**: existing staff become HR
  Admins (so they lose nothing on upgrade); inactive employees' logins are
  closed. Reversible-safe and covered by a test.

Run `python manage.py migrate`. `makemigrations --check` runs in CI so the
models and migrations can never drift.

---

## Product-module tables (expansion)

| Table | Purpose | Notable constraints |
|---|---|---|
| `EmployeeDocument` | Files attached to an employee | Extension allow-list; size checked in `clean()`; `visible_to_employee` gates portal access |
| `PayComponent` | Reusable earning/deduction catalogue | Unique name; `kind` ∈ {earning, deduction} |
| `SalaryComponent` | An employee's recurring component | Unique `(employee, component)`; non-negative amount |
| `PayrollComponent` | Frozen component snapshot on a payslip | Keeps the name/amount even if the catalogue later changes |
| `Announcement` | Company notices | `expires_on` ≥ `starts_on` |
| `Notification` | Per-user in-app notification | Indexed on `(recipient, read_at)` |
| `ChecklistTemplate` / `ChecklistTemplateItem` | Reusable onboarding/offboarding templates | Ordered items |
| `EmployeeChecklist` / `EmployeeChecklistItem` | Assigned checklist instances | Per-item completion with who/when |
| `AttendanceRegularization` | Request to add/fix a past attendance day | Past-date and employment validation; `decide_regularization` permission |

### Recruiting (ATS) tables

| Table | Purpose | Notable constraints |
|---|---|---|
| `JobPosting` | An open role | `openings` ≥ 1; `status` lifecycle (draft→open→filled/closed); `manage_recruitment` permission |
| `Candidate` | A person applying | Email normalised (lower-cased) in `clean()`; résumé extension allow-list |
| `Application` | One candidate in one job's pipeline | **Unique `(job, candidate)`**; `rating` ≤ 5 (DB check); `stage` drives the board; `hired_employee` 1-to-1 with `Employee` |
| `Interview` | A scheduled round + feedback | `recommendation` ∈ strong-yes…strong-no; `completed` flips on feedback |
| `ApplicationNote` | Hiring-team note thread | Ordered newest-first |

Hiring a candidate is transactional: it creates the `Employee`, links it to the
`Application` (`hired_employee`), flips the job to **filled** once its openings
are met, and assigns the standard onboarding checklist — so an applicant becomes
an employee without re-keying any data.

### Performance tables

| Table | Purpose | Notable constraints |
|---|---|---|
| `ReviewCycle` | A review period | `period_end` ≥ `period_start`; status draft→active→closed; `manage_review_cycle` permission |
| `Goal` | An employee goal / OKR | `progress` ≤ 100 (DB check); weight 1–10; status follows progress |
| `Review` | One self or manager review in a cycle | **Unique `(cycle, employee, kind)`**; `overall_rating` ≤ 5 (DB check); `view_team_reviews` permission for managers |

Launching a cycle creates a `Review` per active employee (`kind=self`) and one
per employee who has a manager (`kind=manager`); it is idempotent, so re-running
only fills gaps. Submitting requires a rating and an active cycle; a manager
review can then be **acknowledged** by the employee.

Leave entitlement is no longer a flat annual number: it is computed from the
configured base plus optional **monthly accrual** (pro-rated for mid-year
joiners) and **carry-forward** (capped, and bounded at the join year to avoid
recursion). Half-day leave counts as 0.5 of a working day.
