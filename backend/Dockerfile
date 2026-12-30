# Build context: the repository root (connector plugins live outside backend/).
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN useradd --system --uid 10001 nexum

# Dependencies first (cached until the lock changes). The lock has the exact versions with their checksums, those the
# tests ran with: the same commit gives the same image, today and when going back to it. How to renew it: its first lines.
FROM base AS deps
COPY backend/requirements.lock ./
RUN pip install --no-cache-dir --require-hashes -r requirements.lock

# Integration plugins (ticketing, EDR, identity, threat intelligence): the Mentis packages in plugins/<name>/, the same code in both
# products, registered under the mentis.connectors entry point. Standard library only: installed without
# dependencies, with a pinned build backend and no build isolation (nothing else is fetched), before the app code.
RUN pip install --no-cache-dir "setuptools==75.8.0"
COPY plugins /tmp/plugins
RUN set -e; for p in /tmp/plugins/*/; do \
      if [ -f "$p/pyproject.toml" ]; then pip install --no-cache-dir --no-deps --no-build-isolation "$p"; fi; \
    done; rm -rf /tmp/plugins

FROM deps AS app
COPY backend/pyproject.toml backend/alembic.ini backend/gunicorn.conf.py backend/docker-entrypoint.sh ./
COPY backend/app ./app
COPY backend/migrations ./migrations
# Connector plugins (top-level package `connectors`, discovered at runtime)
COPY connectors ./connectors
# Source simulator (development and demo; runs only as the `simulator` service, profile `sim`)
COPY simulator ./simulator
RUN chmod +x docker-entrypoint.sh && mkdir /data && chown nexum /data
ENV PROMETHEUS_MULTIPROC_DIR=/tmp/prometheus
USER nexum
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health/ready').status==200 else 1)"
ENTRYPOINT ["./docker-entrypoint.sh"]
