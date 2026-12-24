"""Read-only queries on an alarm's source, inside the organization's query limits (docs/DESIGN.md, *Direction*).

A query inside the limits runs at once. A query outside them (a table not allowed, a window too long, the
investigation's query budget spent) is held: it runs only once an analyst approves it (`approved=True`).
A query the source cannot run (no query capability, not a read of its own tables, a table that the source's stored
schema does not have) is refused and never runs.
The query text is never logged; the audit record keeps the tables, the window and the row count.
"""

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import settings as ai_settings
from app.connectors.base import ForbiddenQuery, InvalidQuery, QueryResult
from app.connectors.factory import build_connector
from app.connectors.http import ODD_CONTENT, ConnectorError, SourceHttp, new_client, odd_content
from app.connectors.scope import ANY
from app.core.logging import emit
from app.core.storable import storable
from app.models import Alarm, Connector, SourceSchema
from app.services import audit, working
from app.services.context import Actor


@dataclass
class QueryOutcome:
    status: str  # ok | held | refused | failed
    reason: str | None = None  # why it was held, refused or failed (an error code)
    tables: list[str] = field(default_factory=list)
    result: QueryResult | None = None
    message: str | None = None
    forbidden: bool = False  # refused because it would do more than read this source


def check_limits(tables: list[str], start: datetime, end: datetime, used: int,
                 limits: dict, every_query: bool = False) -> str | None:
    """The first limit the query goes beyond, or None. `every_query`: the approval policy holds every query."""
    if every_query:
        return "approval_policy"
    allowed = set(limits["allowed_tables"])
    if allowed and not set(tables) <= allowed:
        return "table_not_allowed"
    if end - start > timedelta(hours=limits["max_window_hours"]):
        return "window_too_long"
    if used >= limits["max_queries"]:
        return "query_budget_spent"
    return None


async def run_query(db: AsyncSession, actor: Actor, alarm: Alarm, text: str, start: datetime, end: datetime, *,
                    used: int = 0, budget: int | None = None, approved: bool = False,
                    transport: httpx.AsyncBaseTransport | None = None) -> QueryOutcome:
    """Run one query on the alarm's source. `used`: queries the run has already made, of its `budget` (by default the
    organization's queries per investigation)."""
    connector = await db.get(Connector, alarm.connector_id)
    if connector is None or connector.tenant_id != alarm.tenant_id:
        return _refused("source_not_found", [])
    if not connector.enabled:
        return _refused(working.SOURCE_OFF, [], working.SOURCE_OFF_TEXT)
    if end <= start:
        return _refused("invalid_window", [])
    conf = await ai_settings.resolve(db, alarm.tenant_id, alarm.organization_id)
    limits = conf.values["queries"]
    if budget is not None:
        limits = {**limits, "max_queries": budget}
    client = new_client(transport)
    try:
        try:
            plugin, source = build_connector(connector, SourceHttp(client=client))
        except ConnectorError as exc:
            return _failed(exc, [])
        if not plugin.capabilities.query_language:
            return _refused("query_unsupported", [])
        try:
            tables = source.query_tables(text)
        except InvalidQuery as exc:
            out = _refused("query_invalid", [], str(exc))
            out.forbidden = isinstance(exc, ForbiddenQuery)
            return out
        schema = await db.get(SourceSchema, connector.id)
        known = {t["name"].lower() for t in schema.tables} if schema and schema.tables else None
        # A function, or "any table", is no table of the schema: only the list of allowed tables stops it.
        missing = [t for t in tables if known is not None and t != ANY and not t.endswith("()") and t.lower() not in known]
        if missing:  # not sent to the source: the table does not exist in this workspace
            return _refused("table_not_in_source", tables, f"Not in this source: {', '.join(missing)}.")
        # A query held before this rule and approved by an analyst runs as it was approved.
        relative = None if approved else source.relative_time(text)
        if relative:
            return _refused("relative_time", tables, f"'{relative}' counts from now, not from the alarm's time: the "
                            "query would read the wrong period. Remove it and give the period in `start` and `end` "
                            "(ISO 8601, UTC), around the alarm's events.")
        held = check_limits(tables, start, end, used, limits, conf.values["approval"]["queries"] == "approval")
        if held and not approved:
            emit("source.query.held", reason=held, tables=tables, connector_id=str(connector.id))
            return QueryOutcome("held", held, tables)
        try:
            result = await source.query(text, start, end, limits["max_rows"])
        except InvalidQuery as exc:
            return _refused("query_invalid", tables, str(exc))
        except ConnectorError as exc:
            return _failed(exc, tables)
        except ODD_CONTENT as exc:
            return _failed(odd_content(exc), tables)
    finally:
        await client.aclose()
    await audit.record(db, actor, "source.query.run", tenant_id=alarm.tenant_id, target_type="alarm",
                       target_id=alarm.id, target_label=connector.name,
                       changes={"tables": tables, "start": start.isoformat(), "end": end.isoformat(),
                                "rows": len(result.rows), "truncated": result.truncated,
                                "approved": bool(held and approved)},
                       log_fields={"connector_id": str(connector.id), "rows": len(result.rows)})
    return QueryOutcome("ok", None, tables, replace(result, columns=storable(result.columns), rows=storable(result.rows)))


def _refused(reason: str, tables: list[str], message: str | None = None) -> QueryOutcome:
    emit("source.query.refused", reason=reason, tables=tables)
    return QueryOutcome("refused", reason, tables, message=message)


def _failed(exc: ConnectorError, tables: list[str]) -> QueryOutcome:
    emit("source.query.failed", error_code=exc.code, http_status=getattr(exc, "http_status", None), tables=tables)
    return QueryOutcome("failed", exc.code, tables, message=storable(str(exc)[:600]))


__all__ = ["QueryOutcome", "check_limits", "run_query"]
