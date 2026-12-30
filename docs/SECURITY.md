# Security model

This document describes the controls PeopleHub implements and the reasoning
behind them. The results of actively testing these controls are in
[`SECURITY_AUDIT.md`](SECURITY_AUDIT.md).

## 1. Identity & authentication

- **Single sign-in path.** All users authenticate at `/login/`; the Django admin
  login redirects there. Lockout and MFA therefore can't be bypassed via a
  second door.
- **Password policy.** Minimum 12 characters plus Django's similarity, common
  password and numeric validators.
- **Account lockout.** `django-axes` locks a username+IP pair for 15 minutes
  after 5 failures. The lockout key uses the *real* client IP (see §6), so it
  can't be evaded by spoofing `X-Forwarded-For`.
- **Two-step sign-in (TOTP).** Authenticator-app codes with single-use recovery
  codes. **Required** for any account that can see other people's data (HR roles
  and managers); optional for employees. Enforced on every request by
  `MFAMiddleware`, not just at login. Verification attempts are throttled by
  `django-otp`.
- **Invitations & resets.** New employees receive a single-use, 24-hour link to
  set their own password; it's only ever issued for an account with no usable
  password, so it can't take over an existing account. Password reset never
  reveals whether an address exists.
- **Leavers.** Setting an employee inactive closes their login, which also ends
  their active sessions.

## 2. Authorization — roles + relationship + separation of duties

Authorization is decided by three independent checks (see
[`ARCHITECTURE.md` §4](ARCHITECTURE.md)):

**Roles** (Django groups, `core/roles.py`):

| Role | Key permissions |
|---|---|
| HR Admin | All HR models (CRUD), `view_salary`, `decide_leaverequest`, `view_auditlog` |
| HR Officer | Attendance & leave CRUD, `decide_leaverequest`, view people — **no pay** |
| Payroll Officer | Payroll CRUD, `view_salary`, view people — **nothing else** |
| Auditor | View + export everything, **change nothing** |

**Relationship & conflict-of-interest** (`core/policies.py`): ownership, the
manager→report line, and the rule that **nobody acts on their own leave, payroll
or profile**. Salary visibility is its own permission.

The Django admin is accounts-and-roles only: all HR models are **read-only**
there, so even a superuser must go through the application's business rules to
change data (the one break-glass exemption is audited).

## 3. Data protection

- **Confidentiality in the UI.** Salary and payroll are hidden from roles that
  lack `view_salary`/`view_payroll`; employees and managers see only what they
  should. Verified by tests, not just templates.
- **Auditability.** Every create/update/delete and every auth event is recorded
  append-only with field-level diffs, actor and IP. Passwords are masked in the
  diff. The log can't be altered or deleted, even by a superuser.
- **Integrity.** Per-request DB transactions (`ATOMIC_REQUESTS`) plus row locks
  in the service layer make check-then-write operations atomic; DB constraints
  are the final guarantee.

## 4. Web / transport hardening

- **HTTPS everywhere.** HTTP is redirected; HSTS is sent. Cookies use the
  `__Host-` prefix with `Secure`, `HttpOnly`, `SameSite=Lax`.
- **Content-Security-Policy** with `default-src 'none'` and no `unsafe-inline` /
  `unsafe-eval`. All scripts and styles are external files, so the policy is
  strict and XSS has little room even if output escaping were missed.
- **Other headers:** `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`,
  `Referrer-Policy: same-origin`, `Permissions-Policy` locking down device APIs,
  `Cross-Origin-Opener/Resource-Policy`, and `Cache-Control: no-store` so HR
  pages aren't cached by browsers or proxies.
- **CSRF** on every state-changing request; destructive actions are POST-only.
- **Output escaping** via Django templates (autoescape) blocks stored/reflected
  XSS; CSV export neutralises formula injection.
- **Request size** capped (`DATA_UPLOAD_MAX_MEMORY_SIZE`).

## 5. Secure configuration

- Fail-safe: production mode by default; missing secrets/hosts abort startup;
  DEBUG can't be enabled in production.
- Secrets only in the environment; `.env` gitignored; `.env.example` documents
  keys. `manage.py check --deploy` runs in CI.

## 6. Trusting the proxy correctly

The real client IP (used for lockout and the audit log) is read from
`X-Forwarded-For` **only** as many hops from the right as `TRUSTED_PROXY_COUNT`.
With the default of 0, the header is ignored entirely. This prevents an attacker
from forging their IP to dodge rate-limiting or poison the audit trail.

## 7. Supply chain

Dependencies are pinned (`requirements.txt`); `pip-audit` (known CVEs), `bandit`
(static analysis) and Dependabot all run in CI.

## 8. Threat model (STRIDE summary)

| Threat | Mitigation |
|---|---|
| **S**poofing | Single sign-in, lockout, MFA for privileged users, session cookies hardened |
| **T**ampering | CSRF, per-request transactions, DB constraints, append-only audit log |
| **R**epudiation | Audit log with actor + IP + request ID; can't be edited/deleted |
| **I**nformation disclosure | RBAC + object-level checks, salary permission, DEBUG off, no-store, HSTS/TLS |
| **D**enial of service | nginx + axes rate limiting, request-size cap, DB connection limits |
| **E**levation of privilege | Roles not a single admin flag; separation of duties; admin HR data read-only |

## 9. Known limitations / out of scope

- No field-level encryption at rest (rely on DB/disk encryption in your
  infra); no automated PII retention/erasure workflow yet.
- Email delivery security (SPF/DKIM/DMARC) is the deploying org's responsibility.
- This is a code-level and black-box assessment, **not** a certified third-party
  audit or a pen test against your production deployment. Commission an
  independent review before storing real employee data.

## Reporting a vulnerability

Open a private security advisory on the repository, or contact the maintainer
directly. Please don't file public issues for security reports.
