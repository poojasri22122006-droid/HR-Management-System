# Deployment & operations

## Configuration (environment variables)

Everything is configured through the environment; nothing secret lives in the
repo. Copy `.env.example` to `.env` and set values. `.env` is gitignored.

### Required in production
| Variable | Purpose |
|---|---|
| `DJANGO_ENV` | Set to `production` (the default when unset in a served app). |
| `DJANGO_SECRET_KEY` | Long random string. `python -c "import secrets;print(secrets.token_urlsafe(48))"` |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hostnames, e.g. `hr.example.com`. No `*`. |
| `DB_ENGINE=mysql`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | Database. |

### Recommended
| Variable | Purpose |
|---|---|
| `DJANGO_CSRF_TRUSTED_ORIGINS` | e.g. `https://hr.example.com` |
| `TRUSTED_PROXY_COUNT` | Number of reverse proxies in front (1 for the bundled nginx). Controls how `X-Forwarded-For` is trusted. |
| `EMAIL_HOST`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` | Enables invitations, resets and notifications. Without these, those links are shown in-app to HR instead. |
| `MFA_REQUIRED` | Defaults on in production. |
| `HSTS_SECONDS`, `HSTS_INCLUDE_SUBDOMAINS` | Transport security tuning. |

### HR policy (optional)
`LEAVE_CASUAL_DAYS`, `LEAVE_SICK_DAYS`, `LEAVE_ANNUAL_DAYS`, `WEEKEND_DAYS`
(Monday=0), `TIME_ZONE`, `SESSION_IDLE_SECONDS`.

## Option A — Docker Compose (recommended)

The bundled stack is **nginx (TLS) → gunicorn → MySQL 8**, with migrations run
automatically and health checks on every service.

```bash
cp .env.example .env            # set DB_* and the production keys
# TLS certificates:
mkdir -p deploy/certs
#   production: put your real fullchain.pem + privkey.pem here
#   quick test: openssl req -x509 -newkey rsa:2048 -nodes -days 30 \
#       -subj /CN=hr.example.com -keyout deploy/certs/privkey.pem -out deploy/certs/fullchain.pem

docker compose up -d --build
```

- App comes up on ports 80 (redirect) and 443.
- `migrate` runs once and must succeed before `web` starts.
- Containers run as a non-root user, read-only root filesystem, no new
  privileges, all Linux capabilities dropped.
- Create the first administrator:
  ```bash
  docker compose exec web python manage.py createsuperuser
  ```
  Then sign in, set up MFA, and in the admin assign roles (groups) to accounts.

### Health checks
- `GET /healthz/` — process is up (always 200 if serving).
- `GET /readyz/` — database reachable (503 if not). Point your load balancer /
  orchestrator readiness probe here.

## Option B — Any WSGI host (gunicorn/uWSGI behind your own proxy)

```bash
pip install -r requirements-prod.txt
export DJANGO_ENV=production DJANGO_SECRET_KEY=... DJANGO_ALLOWED_HOSTS=hr.example.com
export DB_ENGINE=mysql DB_NAME=... DB_USER=... DB_PASSWORD=... DB_HOST=... DB_PORT=3306
export TRUSTED_PROXY_COUNT=1          # match your proxy layers
python manage.py migrate
python manage.py collectstatic --noinput
gunicorn hrms.wsgi:application --bind 0.0.0.0:8000 --workers 3 --threads 2
```

Terminate TLS at your proxy, forward a trustworthy `X-Forwarded-For`/`-Proto`,
and serve `/healthz/` + `/readyz/` as probes. Static files are served by
WhiteNoise from within gunicorn (hashed, compressed, immutable) — no separate
static host required, though a CDN in front is fine.

## Database setup (MySQL)

```sql
CREATE DATABASE hrms_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'hrms_user'@'%' IDENTIFIED BY 'a-strong-password';
GRANT ALL PRIVILEGES ON hrms_db.* TO 'hrms_user'@'%';
```
Use a dedicated least-privilege user (not root). `mysql_setup.sql` has a
starting point.

## Pre-flight checklist

```bash
python manage.py check --deploy      # must pass with no ERRORs
python manage.py migrate --check     # schema up to date
```
- [ ] `DJANGO_SECRET_KEY` unique and secret; not in version control.
- [ ] `DJANGO_ALLOWED_HOSTS` set to your real hostname(s), no `*`.
- [ ] Real TLS certificate in place; HTTP redirects to HTTPS.
- [ ] `TRUSTED_PROXY_COUNT` matches your actual proxy layers (too high lets
      clients forge their IP; too low breaks lockout/audit IPs).
- [ ] Database user is least-privilege; backups configured.
- [ ] Email configured (or accept in-app invitation links).
- [ ] First admin created, MFA enrolled, roles assigned.
- [ ] Log shipping in place (JSON on stdout).

## Backups & upgrades

- Back up the MySQL database regularly (`mysqldump` or managed snapshots); it
  holds all HR data **and** the audit log.
- To upgrade: pull, `docker compose up -d --build` (migrations run
  automatically). Migrations are forward-tested in CI on SQLite and MySQL.

## Logging

Production logs are JSON lines on stdout, each with a `request_id`; audit entries
carry an `audit` object. Ship stdout to your log platform. The audit **table**
is the durable record of record; the log stream is a mirror for alerting/SIEM.
