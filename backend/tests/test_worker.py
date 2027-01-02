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
    assert w.slots[queue.STREAM].free == worker_mod.CONCURRENCY
    assert w.ai_slots.free == w.ai_slots.limit == 2


async def test_the_ai_places_follow_the_setting_while_the_worker_runs(monkeypatch):
    """Raised or lowered in Platform › AI analysis, without a restart; what is running goes on."""
    import uuid

    from app.worker import __main__ as worker_mod
    limit, running, most, go = 1, 0, 0, asyncio.Event()

    async def setting():
        return limit

    async def job(_run_id, **_):
        nonlocal running, most
        running += 1
        most = max(most, running)
        await go.wait()
        running -= 1

    async def until(n):
        for _ in range(100):
            if running == n:
                return
            await asyncio.sleep(0.05)
        raise AssertionError((running, n))

    monkeypatch.setattr(worker_mod, "READ_BLOCK_MS", 200)
    monkeypatch.setattr(worker_mod, "SETTING_EVERY_S", 0.1)
    monkeypatch.setattr(worker_mod, "parallel_runs", setting)
    monkeypatch.setattr(worker_mod, "run_in_turn", job)
    for _ in range(5):
        await queue.enqueue_analysis(get_redis(), uuid.uuid4())
    w = worker_mod.Worker()
    task = asyncio.create_task(w.run())
    await until(1)
    limit = 4
    await until(4)
    limit = 2
    await asyncio.sleep(0.5)
    assert running == 4 and w.ai_slots.free == 0  # nobody is interrupted
    go.set()
    await until(0)
    w.stopping.set()
    await asyncio.wait_for(task, 5)
    assert most == 4 and w.ai_slots.taken == 0


async def test_the_places_stay_when_the_setting_cannot_be_read(monkeypatch):
    from app.worker import __main__ as worker_mod
    seen = []

    async def down():
        raise OSError("no database")

    monkeypatch.setattr(worker_mod, "emit_error", lambda event, exc, **kw: seen.append((event, kw)))
    monkeypatch.setattr(worker_mod, "parallel_runs", down)
    w = worker_mod.Worker()
    w.ai_slots.resize(7)
    await w.read_setting()
    assert w.ai_slots.limit == 7 and seen == [("system.dependency.unavailable", {"dependency": "database"})]
