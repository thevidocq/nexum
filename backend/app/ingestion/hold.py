"""Hold the imports of some connectors while their alarms are deleted: an import under way would write on rows that are
going, or store its old cursor."""

import asyncio
import secrets
import uuid
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager

from app.core.redis import get_redis
from app.ingestion import queue


class ImportRunning(Exception):
    """An import did not end in the time given."""


@asynccontextmanager
async def imports_held(connector_ids: Sequence[uuid.UUID], wait_s: int) -> AsyncIterator[None]:
    """Takes the workers' own lock of each connector, waiting `wait_s` in all for the imports already running."""
    r, name, held = get_redis(), f"hold-{secrets.token_hex(4)}", []
    waited = 0
    try:
        for cid in sorted(connector_ids):
            key = queue.lock_key(cid)
            while not await r.set(key, name, nx=True, ex=queue.LOCK_TTL):
                if waited >= wait_s:
                    raise ImportRunning
                await asyncio.sleep(1)
                waited += 1
            held.append(key)
        yield
    finally:
        for key in held:
            await queue.release(r, key, name)
