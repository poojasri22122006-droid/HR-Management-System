# The full image already has a compiler and the MySQL client headers, so
# neither stage installs system packages.
FROM python:3.13 AS build
WORKDIR /build
COPY requirements*.txt ./
RUN pip wheel --no-cache-dir --wheel-dir /wheels -r requirements-prod.txt

FROM python:3.13-slim
COPY --from=build /usr/lib/*/libmariadb.so.3 /usr/local/lib/
# MySQL 8's default login method is a client plugin.
COPY --from=build /usr/lib/*/libmariadb3/plugin/caching_sha2_password.so /usr/local/lib/mariadb-plugin/
ENV MARIADB_PLUGIN_DIR=/usr/local/lib/mariadb-plugin
RUN ldconfig && useradd --system --uid 10001 --no-create-home app
COPY --from=build /wheels /wheels
RUN pip install --no-cache-dir --no-index /wheels/* && rm -rf /wheels
WORKDIR /app
COPY manage.py ./
COPY hrms hrms
COPY core core
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DJANGO_ENV=production
# Throwaway values: collectstatic needs settings to load but uses neither.
RUN DJANGO_SECRET_KEY=build DJANGO_ALLOWED_HOSTS=build python manage.py collectstatic --noinput
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD ["python", "-c", \
  "import os,urllib.request as u; h=os.environ['DJANGO_ALLOWED_HOSTS'].split(',')[0]; u.urlopen(u.Request('http://127.0.0.1:8000/readyz/',headers={'Host':h}),timeout=4)"]
CMD ["gunicorn", "hrms.wsgi:application", "--bind=0.0.0.0:8000", "--workers=3", "--threads=2", "--timeout=30", \
     "--max-requests=1000", "--max-requests-jitter=100", "--access-logfile=-", "--worker-tmp-dir=/dev/shm"]
