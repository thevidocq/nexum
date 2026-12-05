FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN useradd --system --uid 10001 nexum

# Dependencies first (cached until pyproject.toml's dependency list changes).
FROM base AS deps
COPY pyproject.toml ./
RUN python -c "import tomllib; print('\n'.join(tomllib.load(open('pyproject.toml','rb'))['project']['dependencies']))" > /requirements.txt \
 && pip install --no-cache-dir -r /requirements.txt

FROM deps AS app
COPY pyproject.toml alembic.ini gunicorn.conf.py docker-entrypoint.sh ./
COPY app ./app
COPY migrations ./migrations
RUN chmod +x docker-entrypoint.sh
ENV PROMETHEUS_MULTIPROC_DIR=/tmp/prometheus
USER nexum
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health/ready').status==200 else 1)"
ENTRYPOINT ["./docker-entrypoint.sh"]
