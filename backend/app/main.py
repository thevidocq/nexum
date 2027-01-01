"""FastAPI application."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError
from sqlalchemy.exc import DataError, OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.middleware import RequestContextMiddleware
from app.api.routes import (
    account,
    admin,
    ai,
    alarms,
    audit,
    auth,
    case_reputation,
    cases,
    connectors,
    data,
    guardrails,
    integrations,
    investigations,
    platform,
    playbooks,
    prompts,
    status,
    system,
    tuning,
)
from app.core.config import get_settings
from app.core.db import dispose_engine
from app.core.errors import AppError
from app.core.logging import configure_logging, emit, emit_error
from app.core.redis import close_redis

# The database answers, but another transaction is on the same rows: a deadlock, a serialization failure, a lock not
# given in time, a statement over its time.
BUSY = ("40P01", "40001", "55P03", "57014")
# What PostgreSQL says of a value it cannot hold: a null character in a text (refused by the driver, without a state) or
# in JSON, a number out of range, half a surrogate pair in JSON.
UNSTORABLE = (None, "22003", "22P05", "22P02")


def _rid(request: Request) -> str | None:
    return request.scope.get("state", {}).get("request_id")


def _error(request: Request, status: int, code: str, message: str, details: dict | None = None,
           headers: dict | None = None) -> JSONResponse:
    body = {"error": {"code": code, "message": message, "request_id": _rid(request)}}
    if details:
        body["error"]["details"] = details
    return JSONResponse(body, status_code=status, headers=headers)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    emit("system.startup", version=get_settings().version)
    yield
    emit("system.shutdown")
    await close_redis()
    await dispose_engine()


def create_app() -> FastAPI:
    configure_logging("api")
    s = get_settings()
    app = FastAPI(title="Nexum", version=s.version, lifespan=lifespan,
                  docs_url="/api/docs" if s.api_docs else None, redoc_url=None,
                  openapi_url="/api/openapi.json" if s.api_docs else None)

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError) -> JSONResponse:
        return _error(request, exc.status_code, exc.code, exc.message, exc.details, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        fields = [{"field": ".".join(str(p) for p in e["loc"][1:]), "type": e["type"]} for e in exc.errors()]
        return _error(request, 422, "validation_error", "Some fields are not valid.", {"fields": fields})

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return _error(request, exc.status_code, code, str(exc.detail))

    @app.exception_handler(DataError)
    async def value_refused(request: Request, exc: DataError) -> JSONResponse:
        """A value of the request the database cannot hold, wherever it is in it: a null character, a number out of
        range. Anything else is a fault of Nexum's own, logged as such."""
        if getattr(exc.orig, "sqlstate", None) not in UNSTORABLE:
            raise exc
        return _error(request, 422, "invalid_value", "A value of the request cannot be stored.")

    @app.exception_handler(UnicodeEncodeError)
    async def text_refused(request: Request, exc: UnicodeEncodeError) -> JSONResponse:
        if exc.reason != "surrogates not allowed":
            raise exc
        return _error(request, 422, "invalid_value", "A value of the request cannot be stored.")

    @app.exception_handler(OperationalError)
    async def db_unavailable(request: Request, exc: OperationalError) -> JSONResponse:
        if getattr(exc.orig, "sqlstate", None) in BUSY:
            emit_error("http.request.failed", exc, path=request.url.path)
            return _error(request, 503, "database_busy", "Others are working on the same data. Try again.")
        emit_error("system.dependency.unavailable", exc, dependency="database")
        return _error(request, 503, "database_unavailable", "The database is not reachable. Try again shortly.")

    @app.exception_handler(RedisError)
    async def queue_unavailable(request: Request, exc: RedisError) -> JSONResponse:
        """What cannot be done without it (stopping an investigation, the limit on sign-ins) says so."""
        emit_error("system.dependency.unavailable", exc, dependency="redis")
        return _error(request, 503, "service_unavailable", "The service is temporarily unavailable. Try again shortly.")

    for module in (system, auth, account, admin, platform, audit, alarms, connectors, ai, investigations, integrations,
                   playbooks, prompts, cases, case_reputation, tuning, status, guardrails, data):
        app.include_router(module.router)
    app.add_middleware(RequestContextMiddleware)
    return app


app = create_app()
