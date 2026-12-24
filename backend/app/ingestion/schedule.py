"""Scheduler side of ingestion: queue due connectors, close runs abandoned by a dead worker."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, select, update

from app.core.db import session_scope
from app.core.logging import bind_context, emit
from app.core.redis import get_redis
from app.ingestion import queue
from app.models import Connector, ConnectorRun, ConnectorState, Organization, Tenant
from app.services import platform_events, working

ABANDONED_AFTER = timedelta(minutes=30)
STALE_AFTER_INTERVALS = 3  # no successful run for 3 poll intervals: the connector is failing (docs/RELIABILITY.md)
STALE_MIN = timedelta(minutes=15)  # never sooner: a short interval with a slow source is not stale


async def enqueue_due() -> dict:
    now = datetime.now(UTC)
    async with session_scope("platform") as db:
        rows = (await db.execute(
            select(Connector.id, Connector.poll_interval_s, ConnectorState.last_run_at, ConnectorState.circuit_open_until)
            .outerjoin(ConnectorState, ConnectorState.connector_id == Connector.id)
            .where(Connector.enabled.is_(True), Connector.organization_id.in_(working.organizations()))
        )).all()
    r = get_redis()
    queued = 0
    for cid, interval, last_run, circuit_until in rows:
        if circuit_until is not None and circuit_until > now:
            continue  # circuit open: wait, then one run probes the source
        if last_run is not None and last_run + timedelta(seconds=interval) > now:
            continue
        if await queue.enqueue(r, cid, ttl_seconds=max(interval * 3, 900)):
            queued += 1
    return {"queued": queued, "connectors": len(rows)}


async def close_abandoned_runs() -> dict:
    """A run still 'running' long after any worker would have finished it belongs to a worker that died. It counts
    as a failed run of its connector (the staleness check then marks a connector that keeps failing so)."""
    async with session_scope("platform") as db:
        closed = (await db.execute(update(ConnectorRun).where(and_(
            ConnectorRun.status == "running", ConnectorRun.started_at < datetime.now(UTC) - ABANDONED_AFTER,
        )).values(status="failed", finished_at=datetime.now(UTC), error_code="abandoned",
                  error_message="The worker stopped during the run; the job was redelivered.")
            .returning(ConnectorRun.connector_id))).scalars().all()
        for connector_id in closed:
            await db.execute(update(ConnectorState).where(ConnectorState.connector_id == connector_id).values(
                consecutive_failures=ConnectorState.consecutive_failures + 1, last_error_code="abandoned",
                last_error_message="The worker stopped during the run."))
        await db.commit()
    return {"closed": len(closed)}


async def check_stale() -> dict:
    """An enabled connector with no successful run for STALE_AFTER_INTERVALS poll intervals is failing, whatever
    its last run said (workers wedged or crashing, jobs never run): health, a log line and a platform event. A
    successful run brings it back and resolves the event (runner._finish)."""
    now = datetime.now(UTC)
    async with session_scope("platform") as db:
        rows = (await db.execute(
            select(Connector.id, Connector.tenant_id, Connector.name, Connector.poll_interval_s,
                   func.greatest(Connector.updated_at, Organization.updated_at, Tenant.updated_at),
                   ConnectorState.last_success_at, ConnectorState.health)
            .join(ConnectorState, ConnectorState.connector_id == Connector.id)
            .join(Organization, Organization.id == Connector.organization_id)
            .join(Tenant, Tenant.id == Connector.tenant_id)
            .where(Connector.enabled.is_(True), Connector.organization_id.in_(working.organizations()),
                   ConnectorState.health != "failing"))).all()
    marked = 0
    for cid, tenant_id, name, interval, changed, last_success, health in rows:
        limit = max(timedelta(seconds=interval * STALE_AFTER_INTERVALS), STALE_MIN)
        # Counted from the last success, or from the last change (created, enabled again, settings fixed, its
        # organization or tenant active again).
        if max(last_success or changed, changed) > now - limit:
            continue
        async with session_scope("tenant", tenant_id) as db:
            res = await db.execute(update(ConnectorState).where(
                ConnectorState.connector_id == cid, ConnectorState.health != "failing")
                .values(health="failing", last_error_code="stale",
                        last_error_message="No successful run for three poll intervals."))
            if res.rowcount != 1:
                continue
            bind_context(connector_id=str(cid))
            emit("connector.state.changed", before=health, after="failing", reason="stale")
            await platform_events.open_problem(db, f"connector:{cid}", "connector.state.changed",
                                               f"Connector {name} is failing: stale", tenant_id=tenant_id,
                                               details={"error_code": "stale"})
            await db.commit()
            marked += 1
    return {"stale": marked}


