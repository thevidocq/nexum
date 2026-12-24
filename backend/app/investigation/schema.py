"""The schema of each queryable source, read once a day and kept (source_schemas), so the investigation knows
which tables exist for this organization and what columns they have, without asking the source each time.

The scheduler queues a refresh for each enabled queryable connector whose schema is older than a day (a failed
read is tried again after an hour); a worker reads it. An administrator can also ask for a refresh.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from redis.exceptions import RedisError
from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert

from app.connectors import registry
from app.connectors.factory import build_connector
from app.connectors.http import ODD_CONTENT, ConnectorError, SourceHttp, new_client, odd_content
from app.core.logging import bind_context, emit, emit_error
from app.core.redis import get_redis
from app.ingestion import queue
from app.models import Connector, SourceSchema
from app.services import working

REFRESH_EVERY = timedelta(hours=24)
RETRY_FAILED_AFTER = timedelta(hours=1)
QUEUED_TTL = 600
PROMPT_TABLES = 200  # tables listed to the model


def now() -> datetime:
    return datetime.now(UTC)


def queued_key(connector_id: uuid.UUID | str) -> str:
    return f"schema:queued:{connector_id}"


def queryable(connector: Connector) -> bool:
    plugin = registry.get(connector.type)
    return bool(plugin and plugin.capabilities.query_language)


async def refresh(connector_id: uuid.UUID, transport: httpx.AsyncBaseTransport | None = None) -> str:
    """Read the source's schema and store it. Returns 'ok', 'failed' or 'skipped'."""
    from app.core.db import session_scope
    async with session_scope("platform") as db:
        connector = await db.get(Connector, connector_id)
    if connector is None or not queryable(connector) or not connector.enabled:
        return "skipped"
    bind_context(tenant_id=connector.tenant_id, connector_id=connector.id)
    client = new_client(transport)
    tables: list[dict[str, Any]] | None = None
    error: ConnectorError | None = None
    try:
        _, source = build_connector(connector, SourceHttp(client=client))
        tables = [{"name": t.name, "columns": [list(c) for c in t.columns], "has_data": t.has_data}
                  for t in await source.schema()]
    except ConnectorError as exc:
        error = exc
    except ODD_CONTENT as exc:
        error = odd_content(exc)
    finally:
        await client.aclose()
    values: dict[str, Any] = {"attempted_at": now()}
    if error is None:
        values |= {"tables": tables, "status": "ok", "refreshed_at": now(), "error_code": None, "error_message": None}
    else:
        values |= {"status": "failed", "error_code": error.code, "error_message": str(error)[:500]}
    async with session_scope("tenant", connector.tenant_id) as db:
        stmt = insert(SourceSchema).values(connector_id=connector.id, tenant_id=connector.tenant_id,
                                           tables=values.pop("tables", []), **values)
        update_values = {k: getattr(stmt.excluded, k) for k in values} | {"version": SourceSchema.version + 1}
        if error is None:
            update_values["tables"] = stmt.excluded.tables
        await db.execute(stmt.on_conflict_do_update(index_elements=["connector_id"], set_=update_values))
        await db.commit()
    if error is None:
        emit("source.schema.refreshed", tables=len(tables or []), with_data=sum(t["has_data"] for t in tables or []))
        return "ok"
    emit("source.schema.failed", error_code=error.code, http_status=error.http_status)
    return "failed"


async def queue_due() -> dict[str, int]:
    """Scheduler: queue a refresh for the queryable connectors whose schema is missing or old."""
    from app.core.db import session_scope
    async with session_scope("platform") as db:
        rows = (await db.execute(
            select(Connector, SourceSchema.status, SourceSchema.attempted_at)
            .outerjoin(SourceSchema, SourceSchema.connector_id == Connector.id)
            .where(Connector.enabled.is_(True), Connector.organization_id.in_(working.organizations()), or_(
                SourceSchema.connector_id.is_(None),
                (SourceSchema.status == "ok") & (SourceSchema.attempted_at < now() - REFRESH_EVERY),
                (SourceSchema.status == "failed") & (SourceSchema.attempted_at < now() - RETRY_FAILED_AFTER))))).all()
    due = [c.id for c, _, _ in rows if queryable(c)]
    queued = 0
    try:
        r = get_redis()
        for cid in due:
            if await r.set(queued_key(cid), "1", nx=True, ex=QUEUED_TTL):
                await queue.enqueue_schema(r, cid)
                queued += 1
    except RedisError as exc:
        emit_error("system.dependency.unavailable", exc, dependency="redis")
    return {"due": len(due), "queued": queued}


async def request_refresh(connector: Connector) -> None:
    """An administrator's request: queued now, whatever the age of the stored schema."""
    r = get_redis()
    await r.delete(queued_key(connector.id))
    await r.set(queued_key(connector.id), "1", ex=QUEUED_TTL)
    await queue.enqueue_schema(r, connector.id)


def prompt_tables(tables: list[dict[str, Any]]) -> list[str]:
    """Table names for the model: those with data (all of them if none is marked), bounded."""
    with_data = [t["name"] for t in tables if t.get("has_data")]
    return (with_data or [t["name"] for t in tables])[:PROMPT_TABLES]


def describe(tables: list[dict[str, Any]], name: str) -> dict[str, Any] | None:
    found = next((t for t in tables if t["name"].lower() == name.lower()), None)
    if found is None:
        return None
    return {"table": found["name"], "has_data": found["has_data"],
            "columns": [{"name": c[0], "type": c[1]} for c in found["columns"]]}


async def stored(db, connector_id: uuid.UUID) -> SourceSchema | None:  # noqa: ANN001 - AsyncSession
    return await db.get(SourceSchema, connector_id)
