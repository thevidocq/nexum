"""The job queues: Redis Streams with a consumer group (at-least-once delivery). `ingest.jobs` carries the short jobs
(connector fetches, source updates, schema reads); `ai.runs` the AI runs, which can last many minutes (a model in
several steps, waits on Mentis) and have their own worker slots, so that they never hold up the ingestion.

A job names a connector. Duplicate jobs are avoided with a per-connector "queued" key; two runs of the same
connector never overlap thanks to a per-connector lock. A job held by a dead worker is reclaimed after
CLAIM_IDLE_MS. Processing is idempotent, so a redelivered job is harmless.
"""

import uuid

from redis.asyncio import Redis
from redis.exceptions import ResponseError

STREAM = "ingest.jobs"
AI_STREAM = "ai.runs"
GROUP = "workers"
CLAIM_IDLE_MS = 15 * 60 * 1000
LOCK_TTL = 15 * 60


def queued_key(connector_id: uuid.UUID | str) -> str:
    return f"ingest:queued:{connector_id}"


def lock_key(connector_id: uuid.UUID | str) -> str:
    return f"ingest:lock:{connector_id}"


async def release(r: Redis, key: str, holder: str) -> None:
    """Lets a lock go, only if `holder` still has it: one that expired may be another's by now."""
    await r.eval("if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end",
                 1, key, holder)


async def ensure_group(r: Redis, stream: str = STREAM) -> None:
    try:
        await r.xgroup_create(stream, GROUP, id="0", mkstream=True)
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
    await r.xadd(AI_STREAM, {"run_id": str(run_id), "kind": "analysis"}, maxlen=100_000, approximate=True)


async def enqueue_sync(r: Redis, outbox_id: uuid.UUID) -> None:
    """Queue the delivery of one outbox item. An item is claimed once (status guard): a duplicate is harmless."""
    await r.xadd(STREAM, {"outbox_id": str(outbox_id), "kind": "sync"}, maxlen=100_000, approximate=True)


async def enqueue_schema(r: Redis, connector_id: uuid.UUID) -> None:
    """Queue a refresh of a source's schema (app.investigation.schema)."""
    await r.xadd(STREAM, {"schema_connector_id": str(connector_id), "kind": "schema"}, maxlen=100_000, approximate=True)


async def enqueue_tuning(r: Redis) -> None:
    """Queue a scan of the detections with repeated false positives (app.tuning): it may ask a model, so with the AI runs."""
    await r.xadd(AI_STREAM, {"kind": "tuning"}, maxlen=100_000, approximate=True)
