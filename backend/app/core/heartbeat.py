"""Service heartbeats in Redis: each worker and scheduler instance reports that it is alive.

A heartbeat is a key with a short TTL; an instance that stops reporting disappears from System status
within HEARTBEAT_TTL seconds. Losing Redis loses only this view, never work.
"""

import json
from datetime import UTC, datetime

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import get_settings

PREFIX = "heartbeat:"
HEARTBEAT_EVERY = 15
HEARTBEAT_TTL = 45


async def beat(r: Redis, service: str, instance: str, **info: object) -> None:
    payload = {"service": service, "instance": instance, "version": get_settings().version,
               "seen_at": datetime.now(UTC).isoformat(), **info}
    try:
        await r.set(f"{PREFIX}{service}:{instance}", json.dumps(payload), ex=HEARTBEAT_TTL)
    except RedisError:
        pass  # the instance keeps working; it only drops out of System status


async def alive(r: Redis) -> list[dict]:
    """Instances that reported within HEARTBEAT_TTL, ordered by service and instance."""
    keys = [k async for k in r.scan_iter(match=f"{PREFIX}*", count=200)]
    if not keys:
        return []
    values = await r.mget(keys)
    found = [json.loads(v) for v in values if v]
    return sorted(found, key=lambda x: (x["service"], x["instance"]))
