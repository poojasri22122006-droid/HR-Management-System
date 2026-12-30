# Contributing

## Local setup

```bash
python -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_demo        # optional demo data
.venv/bin/python manage.py runserver
```

`manage.py` runs in development mode (DEBUG on, MFA optional). See
[`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) for production configuration.

## Before you push

Everything below runs in CI, so run it locally first:

```bash
ruff check .
bandit -q -r core hrms -x core/tests
pip-audit -r requirements.txt
python manage.py makemigrations --check --dry-run
python manage.py test --settings=hrms.test_settings
```

## Coding standards

- **Where logic goes:** data rules in model `clean()` + DB constraints;
  multi-row/atomic operations in `core/services.py`; object-level access in
  `core/policies.py`; views stay thin. See
  [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).
- **Security:** never add inline `<script>`/`style=`/`on*=` — the CSP forbids
  them; put JS/CSS in `core/static/`. Keep secrets in the environment. Add an
  audit entry for any new sensitive action.
- **Tests:** every behavioural change needs a test. Keep coverage ≥ 90%.
- **Migrations:** commit them with the model change; CI fails on drift.
- **Style:** `ruff` (line length 135). Keep functions small and named for intent.

## Commit messages

Conventional-commit style (`feat:`, `fix:`, `docs:`, `chore:`), imperative mood,
explaining the *why*.
