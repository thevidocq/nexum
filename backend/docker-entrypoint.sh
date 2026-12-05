#!/bin/sh
set -e
# Migrations run as the owner role before the API starts; the API itself connects as the application role.
python -m app.migrate
rm -rf "${PROMETHEUS_MULTIPROC_DIR:?}"/* 2>/dev/null || true
exec gunicorn -c gunicorn.conf.py app.main:app
