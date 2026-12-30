# Security Assessment Report — PeopleHub HR Management System

## Executive summary

PeopleHub was assessed by combining a full source-code security review with a
black-box / authenticated penetration test (VAPT) of the running application.
The assessment compared the **original prototype** against the **hardened build**
in this repository, to confirm that identified weaknesses are actually closed in
the running system — not just on paper.

The original prototype, while functional, had the security posture of a student
project: it ran with debugging enabled (leaking stack traces and configuration),
had no brute-force protection, shipped none of the modern browser security
headers, and relied on a single "staff" flag for all of HR access. Several
business-logic flaws also allowed privileged users to act on their own records.

The hardened build resolves all of these. In testing it enforced role-based
access and separation of duties, blocked cross-user data access (IDOR),
required multi-factor authentication for privileged roles, locked out brute-force
attempts, served a strict Content-Security-Policy and full security-header set
over TLS 1.2/1.3 only, and set cookies with the `__Host-` prefix. No open
findings of Medium severity or above remained against the hardened build.

**Residual risk is low** for the tested scope. The main caveat is coverage: this
was an assessment of the application in a local environment, not of a specific
production deployment, and not a certified third-party audit.

## Scope & rules of engagement

- **In-scope:** the PeopleHub application running locally in an isolated
  container — hardened build (`https://hr.example.com` → 127.0.0.1, nginx/TLS →
  gunicorn → MySQL 8.4) and the original prototype (`127.0.0.1:8130`, Django dev
  server) for comparison.
- **Out of scope:** any public or GitHub-hosted copy; every host other than
  `127.0.0.1`; third-party infrastructure. No external systems were touched.
- **Authorization:** the repository owner requested the assessment of their own
  code, run locally.
- **Testing window / data:** single engagement; fictional seed data only.
- **Test types performed:** passive review, active non-intrusive scanning, and
  authenticated authorization/business-logic testing with safe single-request
  proofs of concept. No DoS, data destruction, or mass exploitation.

## Methodology

Aligned to the OWASP Testing Guide and OWASP Top 10 / API Top 10.

1. **Source review** of authentication, authorization, data access, configuration
   and the audit trail.
2. **Automated scanning:** `nikto` (web server), direct TLS inspection via
   `openssl`, and an authenticated Python test harness
   (`/vapt/attack.py`) exercising access control and session security.
3. **Manual authenticated testing** across all six roles: IDOR, privilege
   escalation, forced browsing, separation of duties, CSRF, lockout, MFA gating,
   header and cookie inspection.
4. **Regression confirmation:** the 58-test automated suite (authz, business
   rules, audit integrity) runs against both SQLite and MySQL.

## Findings summary

All findings are against the **original prototype**; each is **Resolved** in the
hardened build. The hardened build produced no open findings ≥ Medium.

| # | Finding | Severity | Status (hardened) |
|---|---------|----------|-------------------|
| 1 | Debug mode leaks stack traces & configuration | High | Resolved |
| 2 | No brute-force / account-lockout protection | High | Resolved |
| 3 | Single-flag access control; no separation of duties | High | Resolved |
| 4 | Privileged users can act on their own records | Medium | Resolved |
| 5 | Missing security headers (no CSP, HSTS, etc.) | Medium | Resolved |
| 6 | Insecure cookie flags; cookies over plain HTTP | Medium | Resolved |
| 7 | No multi-factor authentication | Medium | Resolved |
| 8 | No tamper-evident audit trail | Medium | Resolved |
| 9 | Weak password policy (min 8, no lockout pairing) | Low | Resolved |
| 10 | CSV formula injection in exports | Low | Resolved (pre-existing mitigation retained) |

## Detailed findings

### [High] 1 — Debug mode leaks stack traces and configuration
**Affected:** original prototype, all error paths.
**Category:** Security Misconfiguration (OWASP A05).
**Description:** The prototype runs with `DEBUG=True`, so any error (or a probe to
a non-existent path) returns a full Django traceback, settings and URL
configuration.
**Impact:** Discloses code paths, installed apps, and configuration useful for
further attack.
**Reproduce:** `GET http://127.0.0.1:8130/nonexistent/` → HTML traceback with
`URLconf` listing.
**Evidence:** `/vapt/findings/results.txt` ("DEBUG traceback exposed").
**Remediation (done):** Fail-safe settings — production mode by default, `DEBUG`
cannot be enabled in production, generic 404/500 pages. Confirmed: the hardened
build returns a plain 404 with no traceback.

### [High] 2 — No brute-force protection
**Affected:** original `/login/`.
**Category:** Identification & Authentication Failures (A07).
**Description:** Unlimited password attempts; 8 consecutive wrong passwords were
all served normally (no lockout, no delay).
**Impact:** Online password guessing against any account.
**Evidence:** harness "Account lockout on brute force — 8/8 attempts served".
**Remediation (done):** `django-axes` locks a username+IP pair after 5 failures
for 15 minutes; nginx adds per-IP request limiting on auth paths. Confirmed:
hardened build returns HTTP 429 from the 3rd attempt and records
`login_failed` audit entries. Lockout can't be evaded by spoofing
`X-Forwarded-For` (see §Trusting the proxy in SECURITY.md).

### [High] 3 — Single-flag access control, no separation of duties
**Affected:** original authorization throughout.
**Category:** Broken Access Control (A01).
**Description:** Access was gated on Django's `is_staff` flag, so any staff
account had full HR access including all salaries. There were no distinct roles.
**Impact:** Over-privileged accounts; no least privilege; no way to grant, say,
leave administration without also granting pay visibility.
**Remediation (done):** Six roles via Django groups (HR Admin, HR Officer,
Payroll Officer, Auditor, manager, employee), each with least-privilege
permissions; salary is a separate permission. Confirmed by live tests: an
employee receives 403 on `/records/payroll/`, `/records/employees/`,
`/records/audit/`, and is redirected away from `/admin/`; an HR Officer cannot
see pay.

### [Medium] 4 — Privileged users can act on their own records
**Affected:** original leave approval, payroll, profile editing.
**Category:** Business Logic / Broken Access Control.
**Description:** An HR/staff user who was also an employee could approve their own
leave and edit their own payroll and profile.
**Impact:** Fraud and conflict of interest (self-approved leave, self-edited pay).
**Remediation (done):** `core/policies.py` forbids acting on one's own leave,
payroll or profile; payroll runs skip the operator's own record. Confirmed by
tests `test_hr_cannot_approve_own_leave`, `test_own_records_are_off_limits`.

### [Medium] 5 — Missing security headers
**Affected:** original, all responses.
**Category:** Security Misconfiguration (A05).
**Description:** No Content-Security-Policy, HSTS, Permissions-Policy or
cache-control on sensitive pages.
**Impact:** Larger XSS blast radius; HR pages cacheable; no HTTPS pinning.
**Remediation (done):** Strict CSP (`default-src 'none'`, no `unsafe-*`), HSTS,
`X-Frame-Options`, `nosniff`, `Referrer-Policy`, `Permissions-Policy`,
`Cache-Control: no-store`. Confirmed present on the hardened build; CSP contains
no `unsafe-` tokens (all JS/CSS are external files).

### [Medium] 6 — Insecure cookies over plain HTTP
**Affected:** original session/CSRF cookies.
**Category:** A05 / A07.
**Description:** Cookies were served over HTTP without `Secure`; the CSRF cookie
lacked `HttpOnly`.
**Evidence:** `Set-Cookie: csrftoken=…; SameSite=Lax` (no Secure/HttpOnly).
**Remediation (done):** Hardened build sets
`__Host-csrftoken`/`__Host-sessionid` with `Secure; HttpOnly; SameSite=Lax`, over
HTTPS only, with HTTP→HTTPS redirect. Confirmed in `Set-Cookie` headers.

### [Medium] 7 — No multi-factor authentication
**Remediation (done):** TOTP MFA via `django-otp`, required for all roles that
can see others' data, enforced on every request. Confirmed: `hradmin` and a
manager are redirected to `/security/verify/`; a plain employee is not.

### [Medium] 8 — No audit trail
**Remediation (done):** Append-only `AuditLog` of every data and auth event with
field-level diffs, actor and IP; cannot be edited or deleted even by a superuser
(`test_audit_log_is_append_only`).

### [Low] 9 — Weak password policy
**Remediation (done):** Minimum 12 characters plus Django's validator set.

### [Low] 10 — CSV formula injection
**Status:** The prototype already prefixed dangerous cells; this mitigation is
retained and tested (`test_csv_export_neutralises_formulas_and_is_audited`).

## Verification of the hardened build (live)

| Check | Result |
|---|---|
| IDOR — peer profile / payslip | Blocked (403 / 404) |
| Privilege escalation — employee → payroll/employees/audit/admin | All blocked |
| MFA gating — HR & managers / employees | Enforced / not required (by design) |
| CSRF on state change | Rejected (403) without token |
| Brute force | Locked out (429) after 5 |
| Security headers (CSP/HSTS/XFO/nosniff/Referrer/Cache-Control) | All present; CSP has no `unsafe-*` |
| Cookies | `__Host-` + Secure + HttpOnly + SameSite=Lax |
| DEBUG / error pages | Off; generic 404 |
| TLS | 1.2 & 1.3 only; 1.0/1.1 refused; AEAD ciphers |
| Plain HTTP | 301 → HTTPS |

## Appendix

- **Tooling:** source review; `nikto`; `openssl s_client` (TLS); a custom
  authenticated Python harness; Django test suite (`manage.py test`), `ruff`,
  `bandit`, `pip-audit`.
- **Scanner notes / false positives:** `nikto`'s PHP/ASP XSS signatures
  (phpimageview, myphpnuke, PostNuke, Web Wiz Forums, etc.) are **false
  positives** — those stacks don't exist here; they reflect Django's uniform
  responses. `nuclei` could not be installed in the assessment sandbox (its
  release binary wasn't reachable through the environment's egress proxy); its
  coverage area (misconfiguration/exposure checks) was covered manually and by
  `nikto`.
- **Raw output:** kept under `/vapt/` in the assessment workspace (not committed:
  it contains environment-specific hostnames and is reproducible via
  `/vapt/attack.py`).
- **Coverage honesty:** local environment only; no production deployment tested;
  not a certified third-party audit.
