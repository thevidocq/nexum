"""Gunicorn settings for the API container (Uvicorn workers)."""

import os

from prometheus_client import multiprocess

bind = "0.0.0.0:8000"
worker_class = "uvicorn_worker.UvicornWorker"
workers = int(os.environ.get("NEXUM_API_WORKERS", "4"))
# A worker that hangs longer than this is replaced; graceful restarts finish in-flight requests.
timeout = 60
graceful_timeout = 30
keepalive = 5
# Client IPs come from the reverse proxy (nginx in the "web" container), which sends exactly one address in
# X-Forwarded-For (the client as it established it), never a header the client wrote. The API publishes no port.
forwarded_allow_ips = os.environ.get("NEXUM_TRUSTED_PROXIES", "*")
accesslog = None  # the application logs every request itself (http.request.completed)
errorlog = "-"
loglevel = "warning"
# No runtime control socket: unused, and the root filesystem is read-only.
control_socket_disable = True
max_requests = 5000
max_requests_jitter = 500


def child_exit(_server, worker):
    multiprocess.mark_process_dead(worker.pid)
