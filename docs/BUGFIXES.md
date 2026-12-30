# Defects fixed from the original prototype

The original prototype was reviewed and run before any changes. These are the
concrete defects that were found and fixed. Each has a regression test (see
[`TESTING.md`](TESTING.md)). Security-relevant items are covered in more depth in
[`SECURITY_AUDIT.md`](SECURITY_AUDIT.md).

## Data-loss and correctness (High)

1. **Editing an employee could silently unlink their login.** If the linked
   account was a staff account it was excluded from the form's dropdown, so
   saving any other change cleared the link. *Fix:* the form always includes the
   currently-linked account regardless of its type.
2. **HR users could approve their own leave.** No check compared approver with
   requester. *Fix:* separation-of-duties rule in `policies.py`; the approver can
   never be the subject.
3. **Paid payroll could be edited or deleted.** *Fix:* paid records are immutable
   and undeletable (enforced in `save`/`delete` and the view); corrections go in
   a later month.
4. **Deleting an employee erased all their payroll/attendance history** and left
   their login active. *Fix:* HR foreign keys use `PROTECT`; employees with
   history are deactivated (which also closes their login), not hard-deleted.
5. **Attendance and leave weren't connected.** Someone could be marked "present"
   on an approved-leave day. *Fix:* attendance validates against approved leave;
   approving leave reconciles that period's attendance.
6. **Dates weren't validated against employment.** Attendance, leave and payroll
   were accepted for dates before joining or after leaving — including *paid*
   payroll years in the future. *Fix:* `employment_error()` checks every record
   against the joining/leaving dates and the current date.

## Business-rule and integrity (Medium)

7. **Net-pay constraint rejected valid payroll on SQLite** when deductions
   exactly equalled earnings, due to float comparison. *Fix:* a half-paisa
   tolerance in the `CHECK` constraint (can't hide a real excess, since amounts
   have two decimals).
8. **Inactive employees still accepted new payroll and leave.** *Fix:* employment
   validation blocks records for inactive staff.
9. **Dashboard could show 0 active employees but "1 present"** — it counted
   inactive staff. *Fix:* all dashboard counts are scoped to active employees.
10. **A login with no active profile hit the raw debug 404** instead of a
    friendly message. *Fix:* a dedicated "no profile" page.
11. **All styling disappeared when `DEBUG=0`** because static files 404'd. *Fix:*
    WhiteNoise serves hashed static files in all modes.
12. **Case-only duplicates were accepted on SQLite** ("Engineering" vs
    "engineering", `E1` vs `e1`). *Fix:* case-insensitive uniqueness checks in
    `clean()`, plus normalisation of IDs/emails in the form.

## Minor (Low)

13. **Overlapping-leave error shown twice** (duplicated check). *Fix:* single
    source of truth in the model.
14. **Re-running `seed_demo` on another day created overlapping leave.** *Fix:*
    the seeder is idempotent and skips people who already have leave.
15. **Department counts disagreed** between the list (counted inactive) and the
    dashboard (didn't). *Fix:* both count active employees consistently.
16. **Mobile tables broke words mid-character** ("Decem-ber"). *Fix:* responsive
    table and typography adjustments.

## Found during the product expansion

17. **Unbounded recursion in leave carry-forward.** When carry-forward was
    enabled, computing a year's balance recursed into the previous year with no
    base case, eventually raising `RecursionError`. *Fix:* carry-forward stops
    at the employee's join year — there is no balance to carry from before they
    joined. Covered by a regression test.

## Beyond fixes

On top of these repairs the application gained role-based access control,
separation of duties, an append-only audit log, MFA, account lockout, leave
balances, payslips, a manager self-service view, holiday handling, hardened
settings and headers, a Docker/CI/operations story, and a documentation set. A
later release added salary components and PDF payslips, employee documents,
onboarding/offboarding checklists, a directory and org chart, announcements, a
notification centre, attendance-correction requests, a reports dashboard, a
read-only REST API and a light/dark design system — see
[`ROADMAP.md`](ROADMAP.md) and the other files in `docs/`.
