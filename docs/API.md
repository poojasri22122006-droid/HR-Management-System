# REST API

PeopleHub exposes a **read-only**, token-authenticated JSON API under `/api/`.
It is intended for integrations, reporting and a future mobile client. Writes
still go through the web application, where validation, approvals, separation of
duties and the audit trail are enforced.

## Authentication

Obtain a token with the account's own username and password:

```bash
curl -s -X POST https://hr.example.com/api/token/ \
  -d "username=priya&password=••••••"
# {"token": "9c1f…"}
```

Send the token on every request:

```bash
curl -s https://hr.example.com/api/employees/ \
  -H "Authorization: Token 9c1f…"
```

- Tokens are issued by Django REST Framework's `obtain_auth_token`.
- Requests are rate-limited (120/min per user by default, configurable).
- Session authentication also works for the browsable API when signed in.

## Scoping — the API respects roles

Every endpoint returns **only what the caller is allowed to see**, using the same
policy layer as the web app:

| Caller | `employees` / `attendance` / `leave` / `payroll` |
|---|---|
| HR / Payroll / Auditor roles (with the matching `view_*` permission) | all rows |
| A plain employee | only their own rows |
| An account not linked to an employee | `403` |

`departments` is visible to any authenticated user.

## Endpoints

| Method | Path | Returns |
|---|---|---|
| `POST` | `/api/token/` | An auth token for valid credentials |
| `GET` | `/api/employees/` · `/api/employees/{id}/` | Employee directory records |
| `GET` | `/api/departments/` | Departments |
| `GET` | `/api/attendance/` | Attendance records |
| `GET` | `/api/leave/` | Leave requests (with computed working days) |
| `GET` | `/api/payroll/` | Payroll with gross and net salary |

All list endpoints are paginated (`?page=`, 25 per page).

### Example

```json
GET /api/payroll/
{
  "count": 1,
  "results": [
    {
      "id": 42, "employee": "Arjun Mehta", "month": "2026-12-01",
      "basic_salary": "42000.00", "allowances": "0.00", "deductions": "0.00",
      "gross_salary": "52000.00", "net_salary": "46260.00", "paid": true
    }
  ]
}
```

## What the API does not do

- No create/update/delete — it is deliberately read-only.
- No salary fields for callers without the `view_salary` permission context in
  the web app; the payroll endpoint itself requires `view_payroll`.
- No bulk export of other people's data to an unprivileged account.
