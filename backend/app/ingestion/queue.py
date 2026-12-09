"""The job queue (connector fetches and AI analyses): a Redis Stream with a consumer group (at-least-once delivery).

A job names a connector. Duplicate jobs are avoided with a per-connector "queued" key; two runs of the same
connector never overlap thanks to a per-connector lock. A job held by a dead worker is reclaimed after
CLAIM_IDLE_MS. Processing is idempotent, so a redelivered job is harmless.
"""

import uuid

from redis.asyncio import Redis
from redis.exceptions import ResponseError

STREAM = "ingest.jobs"
GROUP = "workers"
CLAIM_IDLE_MS = 15 * 60 * 1000
LOCK_TTL = 15 * 60


def queued_key(connector_id: uuid.UUID | str) -> str:
    return f"ingest:queued:{connector_id}"


def lock_key(connector_id: uuid.UUID | str) -> str:
    return f"ingest:lock:{connector_id}"


async def ensure_group(r: Redis) -> None:
    try:
        await r.xgroup_create(STREAM, GROUP, id="0", mkstream=True)
    except ResponseError as exc:
        if "BUSYGROUP" not in str(exc):
            raise


async def enqueue(r: Redis, connector_id: uuid.UUID, ttl_seconds: int) -> bool:
    """Queue a fetch job unless one is already queued for this connector."""
    if not await r.set(queued_key(connector_id), "1", nx=True, ex=ttl_seconds):
        return False
    await r.xadd(STREAM, {"connector_id": str(connector_id), "kind": "fetch"}, maxlen=100_000, approximate=True)
    return True


async def enqueue_analysis(r: Redis, run_id: uuid.UUID) -> None:
    """Queue an AI analysis run. A run is taken once (status guard), so a duplicate job is harmless."""
    await r.xadd(STREAM, {"run_id": str(run_id), "kind": "analysis"}, maxlen=100_000, approximate=True)


async def enqueue_sync(r: Redis, outbox_id: uuid.UUID) -> None:
    """Queue the delivery of one outbox item. An item is claimed once (status guard): a duplicate is harmless."""
    await r.xadd(STREAM, {"outbox_id": str(outbox_id), "kind": "sync"}, maxlen=100_000, approximate=True)


async def enqueue_schema(r: Redis, connector_id: uuid.UUID) -> None:
    """Queue a refresh of a source's schema (app.investigation.schema)."""
    await r.xadd(STREAM, {"schema_connector_id": str(connector_id), "kind": "schema"}, maxlen=100_000, approximate=True)
