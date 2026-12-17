"""FastAPI application."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.middleware import RequestContextMiddleware
from app.api.routes import (
    account,
    admin,
    ai,
    alarms,
    audit,
    auth,
    cases,
    connectors,
    integrations,
    investigations,
    platform,
    playbooks,
    system,
    tuning,
)
from app.core.config import get_settings
from app.core.db import dispose_engine
from app.core.errors import AppError
from app.core.logging import configure_logging, emit, emit_error
from app.core.redis import close_redis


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

    @app.exception_handler(OperationalError)
    async def db_unavailable(request: Request, exc: OperationalError) -> JSONResponse:
        emit_error("system.dependency.unavailable", exc, dependency="database")
        return _error(request, 503, "database_unavailable", "The database is not reachable. Try again shortly.")

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception) -> JSONResponse:
        if not getattr(exc, "nexum_logged", False):
            emit_error("http.request.failed", exc, path=request.url.path)
        return _error(request, 500, "internal_error", "Something went wrong. Quote the error code to support.")

    for module in (system, auth, account, admin, platform, audit, alarms, connectors, ai, investigations, integrations,
                   playbooks, cases, tuning):
        app.include_router(module.router)
    app.add_middleware(RequestContextMiddleware)
    return app


app = create_app()
