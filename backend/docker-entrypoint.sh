#!/bin/sh
set -e
# Migrations run as the owner role before the API starts; the API itself connects as the application role.
python -m app.migrate
# Prometheus multi-process files: one directory shared by the Gunicorn workers, empty at every start.
# /tmp is a tmpfs, so the directory must be created here, not in the image.
rm -rf "${PROMETHEUS_MULTIPROC_DIR:?}"
mkdir -p "$PROMETHEUS_MULTIPROC_DIR"
exec gunicorn -c gunicorn.conf.py app.main:app
