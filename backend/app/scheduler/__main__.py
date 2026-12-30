"""Scheduler: one active instance (Redis lock with TTL), runs periodic jobs.

Jobs: queue due connectors and due source updates (every 5 s), group new alarms into cases (15 s, before the
automatic investigations), queue automatic AI analyses (30 s), queue
source schema refreshes (5 min; each schema is read once a day), close runs abandoned by a dead
worker (5 min), purge expired sessions, one-time links, idempotency keys and old records (hourly), verify every
audit chain (daily).
"""

import asyncio
import signal
import socket
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from redis.exceptions import RedisError
from sqlalchemy import delete

from app.ai import run_control
from app.ai.runs import queue_automatic
from app.cases import grouping
from app.cli import audit_verify
from app.core.db import dispose_engine, session_scope
from app.core.heartbeat import HEARTBEAT_EVERY, beat
from app.core.logging import bind_context, configure_logging, emit, emit_error
from app.core.redis import close_redis, get_redis
from app.guardrails import events as guardrail_events
from app.ingestion.schedule import check_stale, close_abandoned_runs, enqueue_due
from app.investigation import schema as source_schema
from app.models import IdempotencyKey, UserToken
from app.services import auth, retention
from app.services.stalled import release_stalled
from app.sync import outbox
from app.tuning import service as tuning

LOCK_KEY = "scheduler:leader"
LOCK_TTL = 30
TICK = 5


@dataclass
class Job:
    name: str
    every_seconds: int
    run: Callable[[], Awaitable[dict]]
    last_run: float = 0.0


async def purge_expired() -> dict:
    async with session_scope("platform") as db:
        sessions = await auth.purge_expired(db)
        links = (await db.execute(delete(UserToken).where(UserToken.expires_at < datetime.now(UTC)))).rowcount or 0
        keys = (await db.execute(delete(IdempotencyKey).where(
            IdempotencyKey.created_at < datetime.now(UTC) - timedelta(hours=24)))).rowcount or 0
        await db.commit()
        interventions = await guardrail_events.purge(db)
    done = {"sessions": sessions, "links": links, "idempotency_keys": keys, "guardrail_events": interventions,
            **await retention.purge()}
    emit("retention.purge.completed", **done)
    return done


async def verify_audit() -> dict:
    code = await audit_verify()
    return {"ok": code == 0}


async def recover_runs() -> dict:
    async with session_scope("platform") as db:
        return await run_control.recover_lost(db)


async def group_alarms() -> dict:
    async with session_scope("platform") as db:
        return await grouping.run(db)


async def automatic_analyses() -> dict:
    async with session_scope("platform") as db:
        return await queue_automatic(db)


async def release_stalled_alarms() -> dict:
    async with session_scope("platform") as db:
        return await release_stalled(db)


JOBS = [
    Job("enqueue_connectors", 5, enqueue_due),
    Job("relay_outbox", 5, outbox.relay),
    Job("refresh_schemas", 300, source_schema.queue_due),
    Job("group_alarms", 15, group_alarms),
    Job("automatic_analyses", 30, automatic_analyses),
    Job("recover_runs", 60, recover_runs),
    Job("close_abandoned_runs", 300, close_abandoned_runs),
    Job("check_stale_connectors", 60, check_stale),
    Job("release_stalled_alarms", 300, release_stalled_alarms),
    Job("purge_expired", 3600, purge_expired),
    Job("detection_tuning", 3600, tuning.queue_scan),
    Job("audit_verify", 86400, verify_audit),
]


class Scheduler:
    def __init__(self) -> None:
        self.instance = f"{socket.gethostname()}:{uuid.uuid4().hex[:8]}"
        self.leader = False
        self.stopping = asyncio.Event()

    async def _hold_lock(self) -> bool:
        r = get_redis()
        try:
            if self.leader:
                # Extend only if we still hold it.
                held = await r.eval(
                    "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('expire', KEYS[1], ARGV[2]) "
                    "else return 0 end", 1, LOCK_KEY, self.instance, LOCK_TTL)
                self.leader = bool(held)
            else:
                self.leader = bool(await r.set(LOCK_KEY, self.instance, nx=True, ex=LOCK_TTL))
                if self.leader:
                    emit("scheduler.leadership.acquired", instance=self.instance)
        except RedisError as exc:
            # Without Redis no instance can prove it is the only one: run nothing until it is back.
            if self.leader:
                emit_error("system.dependency.unavailable", exc, dependency="redis")
            self.leader = False
        return self.leader

    async def _keep(self) -> None:
        """The place of leader and the heartbeat, apart from the jobs: a long one never costs them."""
        last_beat = 0.0
        while True:
            try:
                leader = await self._hold_lock()
                if last_beat == 0.0 or time.monotonic() - last_beat >= HEARTBEAT_EVERY:
                    last_beat = time.monotonic()
                    await beat(get_redis(), "scheduler", self.instance, leader=leader)
            except Exception as exc:  # noqa: BLE001 - without this task the place would be believed held for ever
                self.leader = False
                emit_error("system.dependency.unavailable", exc, dependency="redis")
            await asyncio.sleep(TICK)

    async def run(self) -> None:
        emit("system.startup", instance=self.instance)
        await self._hold_lock()
        keeping = asyncio.create_task(self._keep())
        try:
            await self._work()
        finally:
            keeping.cancel()
            await asyncio.gather(keeping, return_exceptions=True)
        if self.leader:
            try:
                await get_redis().eval("if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) "
                                       "else return 0 end", 1, LOCK_KEY, self.instance)
            except RedisError:
                pass
        emit("system.shutdown", instance=self.instance)

    async def _work(self) -> None:
        while not self.stopping.is_set():
            if self.leader:
                now = time.monotonic()
                for job in JOBS:
                    if self.stopping.is_set() or not self.leader:
                        break  # another instance has the place, or this one ends
                    if now - job.last_run >= job.every_seconds or job.last_run == 0.0:
                        job.last_run = now
                        await self._run_job(job)
            try:
                await asyncio.wait_for(self.stopping.wait(), timeout=TICK)
            except TimeoutError:
                pass

    async def _run_job(self, job: Job) -> None:
        job_id = uuid.uuid4().hex
        bind_context(job_id=job_id, job=job.name)
        start = time.perf_counter()
        try:
            result = await job.run()
            emit("scheduler.job.completed", duration_ms=round((time.perf_counter() - start) * 1000), **result)
        except Exception as exc:  # noqa: BLE001 - a failing job must not stop the scheduler
            emit_error("scheduler.job.failed", exc)
        finally:
            bind_context(job_id=None, job=None)


async def main() -> None:
    configure_logging("scheduler")
    sched = Scheduler()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, sched.stopping.set)
    try:
        await sched.run()
    finally:
        await close_redis()
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
