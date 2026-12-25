"""Database engine, sessions and the row-level security context.

Every transaction starts by setting two PostgreSQL settings, local to the transaction:

- `app.scope`     'tenant' (default), 'platform' (super admin and authentication) or 'none'
- `app.tenant_id` the tenant of the request, or ''

Row-level security policies on tenant-owned tables read them (see migrations/versions/0001).
The scope lives in `session.info` and is re-applied at the start of every transaction (also after a
commit), so code can never run a query without it.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session

from app.core.config import get_settings

Scope = Literal["tenant", "platform", "none"]

_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    global _engine, _sessionmaker
    if _engine is None:
        s = get_settings()
        _engine = create_async_engine(
            s.database_url,
            hide_parameters=True,  # a database error never writes the values (payloads, entities) into the log
            pool_size=s.db_pool_size,
            max_overflow=s.db_max_overflow,
            pool_pre_ping=True,
            # No JIT: compiling a query took PostgreSQL longer (0.1-2 s) than running it, on pages of a few thousand alarms.
            connect_args={"options": f"-c jit=off -c lock_timeout={s.db_lock_timeout} "
                                     f"-c statement_timeout={s.db_statement_timeout}"},
        )
        _sessionmaker = async_sessionmaker(_engine, expire_on_commit=False, autoflush=False)
    return _engine


async def dispose_engine() -> None:
    global _engine, _sessionmaker
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _sessionmaker = None


@event.listens_for(Session, "after_begin")
def _apply_scope(session: Session, _transaction, connection) -> None:
    scope = session.info.get("scope", "none")
    tenant_id = session.info.get("tenant_id") or ""
    connection.execute(
        text("SELECT set_config('app.scope', :scope, true), set_config('app.tenant_id', :tid, true)"),
        {"scope": scope, "tid": str(tenant_id)},
    )


def new_session(scope: Scope = "none", tenant_id: object | None = None) -> AsyncSession:
    get_engine()
    assert _sessionmaker is not None
    session = _sessionmaker()
    set_scope(session, scope, tenant_id)
    return session


def set_scope(session: AsyncSession, scope: Scope, tenant_id: object | None = None) -> None:
    """Change the scope. Applies from the next transaction: call before the first query, or after commit."""
    if scope == "tenant" and tenant_id is None:
        raise ValueError("tenant scope needs a tenant_id")
    session.info["scope"] = scope
    session.info["tenant_id"] = str(tenant_id) if tenant_id is not None else ""


@asynccontextmanager
async def session_scope(scope: Scope = "none", tenant_id: object | None = None) -> AsyncIterator[AsyncSession]:
    session = new_session(scope, tenant_id)
    try:
        yield session
    finally:
        await session.close()
