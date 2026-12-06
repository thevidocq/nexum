"""Scheduler side of ingestion: queue due connectors, close runs abandoned by a dead worker."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, select, update

from app.core.db import session_scope
from app.core.redis import get_redis
from app.ingestion import queue
from app.models import Connector, ConnectorRun, ConnectorState

ABANDONED_AFTER = timedelta(minutes=30)


async def enqueue_due() -> dict:
    now = datetime.now(UTC)
    async with session_scope("platform") as db:
        rows = (await db.execute(
            select(Connector.id, Connector.poll_interval_s, ConnectorState.last_run_at, ConnectorState.circuit_open_until)
            .outerjoin(ConnectorState, ConnectorState.connector_id == Connector.id)
            .where(Connector.enabled.is_(True))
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
    """A run still 'running' long after any worker would have finished it belongs to a worker that died."""
    async with session_scope("platform") as db:
        res = await db.execute(update(ConnectorRun).where(and_(
            ConnectorRun.status == "running", ConnectorRun.started_at < datetime.now(UTC) - ABANDONED_AFTER,
        )).values(status="failed", finished_at=datetime.now(UTC), error_code="abandoned",
                  error_message="The worker stopped during the run; the job was redelivered."))
        await db.commit()
    return {"closed": res.rowcount or 0}


