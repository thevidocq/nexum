"""Worker queue loop: blocking reads on an empty queue are not errors."""

import asyncio

from app.core.redis import blocking_redis, get_redis
from app.ingestion import queue


async def test_blocking_read_outlasts_shared_client_timeout():
    r = get_redis()
    await queue.ensure_group(r)
    reader = blocking_redis(3000)
    try:
        resp = await reader.xreadgroup(queue.GROUP, "t", {queue.STREAM: ">"}, count=1, block=3000)
    finally:
        await reader.aclose()
    assert not resp

async def test_worker_idles_without_errors(monkeypatch):
    from app.worker import __main__ as worker_mod

    events = []
    monkeypatch.setattr(worker_mod, "READ_BLOCK_MS", 2500)
    monkeypatch.setattr(worker_mod, "emit_error", lambda event, exc, **kw: events.append(event))
    w = worker_mod.Worker()
    task = asyncio.create_task(w.run())
    await asyncio.sleep(6)
    w.stopping.set()
    await asyncio.wait_for(task, timeout=10)
    assert events == []
    assert w.slots[queue.STREAM]._value == worker_mod.CONCURRENCY
    assert w.slots[queue.AI_STREAM]._value == worker_mod.AI_CONCURRENCY
