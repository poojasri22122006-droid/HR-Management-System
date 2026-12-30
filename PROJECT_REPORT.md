# Project report — PeopleHub HR Management System
**Task ID:** PY-EN-001
**Domain:** Enterprise / Human Resource Management
**Technology:** Python, Django, MySQL, HTML, CSS, JavaScript
**Student:** [Your name]
**Institution:** [Your college]
**Internship:** Python Full Stack

## Abstract
PeopleHub is a role-based HR management web application (Django + MySQL) covering
employees, departments, attendance, leave, payroll and employee/manager
self-service, built with production-grade access control, auditability and
operational hardening.

This report is a short index. The detailed write-up now lives in `docs/`:

| Topic | Document |
|---|---|
| Full feature tour (with screenshots) | `docs/FEATURES.md` |
| System design & architecture | `docs/ARCHITECTURE.md` |
| Data model & ER diagram | `docs/DATABASE.md` |
| Security model & threat model | `docs/SECURITY.md` |
| Penetration-test report (VAPT) | `docs/SECURITY_AUDIT.md` |
| Deployment & operations | `docs/DEPLOYMENT.md` |
| Testing & CI | `docs/TESTING.md` |
| Defects fixed from the prototype | `docs/BUGFIXES.md` |

## Objectives
- Store employees and departments in a relational database.
- Role-based CRUD with least privilege and separation of duties.
- Record daily attendance with duplicate and date-range prevention.
- Support a full leave workflow with balances, holidays and approvals.
- Record monthly payroll, lock paid records, and produce payslips.
- Restrict employees to their own information; give managers their team.
- Record an append-only audit trail of every change and sign-in.
- Display key HR metrics and export records to CSV.

## Technology
Python, Django 5.2, MySQL 8 (SQLite for the local demo), gunicorn, nginx,
WhiteNoise, django-axes, django-otp, Docker, GitHub Actions.

## Test cases
Automated suite: 58 tests, 94% coverage, passing on SQLite and MySQL. See
`docs/TESTING.md` for the full list and `docs/BUGFIXES.md` for the regression
coverage of each original defect.

## Conclusion
PeopleHub demonstrates full-stack web development with Django: relational data
modelling, role-based authentication and authorization, form and database-level
validation, auditability, a security assessment, and a complete deployment and
testing story. It can be extended with further HR modules as needed.

**Student note:** fill in your own name/institution details at the top of this
file and verify every requirement against your internship brief. Follow your
provider's policy on disclosing any AI assistance used.
