"""Health probes, Prometheus metrics (internal network only: nginx does not proxy them) and client error reports."""

from fastapi import APIRouter, Depends, Request, Response
from redis.exceptions import RedisError
from sqlalchemy import text

from app.api.deps import Signed, signed_in
from app.api.schemas import ClientErrorIn
from app.core import ratelimit
from app.core.db import session_scope
from app.core.logging import emit
from app.core.metrics import render
from app.core.redis import get_redis

router = APIRouter(tags=["system"])


@router.get("/health/live")
async def live() -> dict:
    return {"status": "ok"}


@router.get("/health/ready")
async def ready(response: Response) -> dict:
    checks: dict[str, str] = {}
    try:
        async with session_scope("none") as db:
            head = await db.scalar(text("SELECT version_num FROM alembic_version"))
        checks["database"] = "ok" if head else "no_migrations"
    except Exception as exc:  # noqa: BLE001 - any failure means not ready
        checks["database"] = type(exc).__name__
    try:
        await get_redis().ping()
        checks["redis"] = "ok"
    except (RedisError, OSError) as exc:
        checks["redis"] = type(exc).__name__
    # Redis is not required to serve requests (docs/RELIABILITY.md): readiness depends on the database only.
    ok = checks["database"] == "ok"
    if not ok:
        response.status_code = 503
    return {"status": "ok" if ok else "unavailable", "checks": checks}


@router.get("/metrics")
async def metrics() -> Response:
    body, content_type = render()
    return Response(body, media_type=content_type)


@router.post("/api/v1/client-errors", status_code=204)
async def client_error(body: ClientErrorIn, request: Request, s: Signed = Depends(signed_in)) -> Response:
    await ratelimit.hit("client-errors", str(s.user.id), 30)
    emit("ui.error.reported", route=body.route, kind=body.kind, message=body.message[:500],
         failed_request_id=body.request_id, build=body.build,
         user_agent=(request.headers.get("user-agent") or "")[:200])
    return Response(status_code=204)
