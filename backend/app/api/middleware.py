"""Request context, access log, metrics and CSRF protection (pure ASGI middleware)."""

import re
import time
import uuid

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging import bind_context, clear_context, emit, emit_error
from app.core.metrics import HTTP_DURATION, HTTP_REQUESTS

_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
CSRF_HEADER = b"x-nexum-client"
# Paths that do not need the client header (probes, metrics).
CSRF_EXEMPT = ("/health/", "/metrics")


def _header(scope: Scope, name: bytes) -> str | None:
    for key, value in scope.get("headers", []):
        if key == name:
            return value.decode("latin-1")
    return None


class RequestContextMiddleware:
    """Binds request_id (from X-Request-ID if well-formed, else new), logs every request, records metrics.

    CSRF: unsafe methods under /api/ must carry the `X-Nexum-Client` header. A cross-site form cannot set it,
    and a cross-site script cannot send it without a CORS preflight, which the API never grants.
    """

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = _header(scope, b"x-request-id")
        request_id = incoming if incoming and _REQUEST_ID.match(incoming) else uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        clear_context()
        bind_context(request_id=request_id)
        method = scope["method"]
        path = scope["path"]
        start = time.perf_counter()
        status_holder: dict = {"status": 500}

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                status_holder["status"] = message["status"]
                status_holder["started"] = True
                headers = list(message.get("headers", []))
                headers.append((b"x-request-id", request_id.encode()))
                message["headers"] = headers
            await send(message)

        if (method in UNSAFE and path.startswith("/api/") and not path.startswith(CSRF_EXEMPT)
                and _header(scope, CSRF_HEADER) is None):
            await _answer(send_wrapper, 403, "csrf_header_missing", "Missing client header.", request_id)
        else:
            try:
                await self.app(scope, receive, send_wrapper)
            except Exception as exc:
                # Logged and answered here, with the request's context and its X-Request-ID (the app's handler for
                # it would run outside this middleware, after the context is cleared).
                emit_error("http.request.failed", exc, path=path)
                if status_holder.get("started"):
                    raise  # the answer had begun: nothing else can be sent
                await _answer(send_wrapper, 500, "internal_error",
                              "Something went wrong. Quote the error code to support.", request_id)
            finally:
                route = scope.get("route")
                template = getattr(route, "path", None) or "unmatched"
                duration = time.perf_counter() - start
                status = status_holder["status"]
                if not path.startswith(CSRF_EXEMPT):
                    emit("http.request.completed", method=method, route=template, status=status,
                         duration_ms=round(duration * 1000, 1))
                HTTP_REQUESTS.labels(template, method, str(status)).inc()
                HTTP_DURATION.labels(template, method).observe(duration)
                clear_context()


async def _answer(send, status: int, code: str, message: str, request_id: str) -> None:
    import json

    body = json.dumps({"error": {"code": code, "message": message, "request_id": request_id}}).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})
