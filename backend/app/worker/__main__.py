"""Worker: consumes the job queues (app.ingestion.queue): connector fetches, source updates and schema reads, and the
AI runs on a queue of their own.

Several workers can run (`docker compose up --scale worker=N`); each processes up to NEXUM_WORKER_CONCURRENCY short
jobs and NEXUM_WORKER_AI_CONCURRENCY AI runs at a time, so that long investigations never hold up the ingestion.
"""

import asyncio
import os
import signal
import socket
import uuid

from redis.exceptions import RedisError

from app.ai.engine import run_analysis
from app.core.db import dispose_engine
from app.core.heartbeat import HEARTBEAT_EVERY, beat
from app.core.logging import bind_context, clear_context, configure_logging, emit, emit_error
from app.core.redis import blocking_redis, close_redis, get_redis
from app.ingestion import queue
from app.ingestion.runner import run_fetch
from app.investigation import schema as source_schema
from app.sync import outbox

CONCURRENCY = int(os.environ.get("NEXUM_WORKER_CONCURRENCY", "4"))
AI_CONCURRENCY = int(os.environ.get("NEXUM_WORKER_AI_CONCURRENCY", "8"))
READ_BLOCK_MS = 5000


class Worker:
    def __init__(self) -> None:
        self.name = f"{socket.gethostname()}:{os.getpid()}"
        self.stopping = asyncio.Event()
        self.slots = {queue.STREAM: asyncio.Semaphore(CONCURRENCY), queue.AI_STREAM: asyncio.Semaphore(AI_CONCURRENCY)}
        self.tasks: set[asyncio.Task] = set()

    async def handle(self, stream: str, message_id: str, fields: dict) -> None:
        r = get_redis()
        connector_id = fields.get("connector_id", "")
        clear_context()
        bind_context(job_id=message_id, connector_id=connector_id or None)
        try:
            if fields.get("kind") == "analysis":
                await run_analysis(uuid.UUID(fields["run_id"]))
                return
            if fields.get("kind") == "schema":
                try:
                    await source_schema.refresh(uuid.UUID(fields["schema_connector_id"]))
                finally:
                    await r.delete(source_schema.queued_key(fields["schema_connector_id"]))
                return
            if fields.get("kind") == "sync":
                try:
                    await outbox.deliver(uuid.UUID(fields["outbox_id"]))
                finally:
                    await r.delete(outbox.queued_key(fields["outbox_id"]))
                return
            cid = uuid.UUID(connector_id)
            if await r.set(queue.lock_key(cid), self.name, nx=True, ex=queue.LOCK_TTL):
                try:
                    await run_fetch(cid, job_id=message_id)
                finally:
                    await r.delete(queue.lock_key(cid))
        except Exception as exc:  # noqa: BLE001 - one failing job must not stop the worker
            emit_error("connector.run.failed", exc, msg="Job failed outside the connector run")
        finally:
            try:
                await r.xack(stream, queue.GROUP, message_id)
                if connector_id:
                    await r.delete(queue.queued_key(connector_id))
            except RedisError as exc:
                # Not acknowledged: the job is redelivered after CLAIM_IDLE_MS; processing is idempotent.
                emit_error("system.dependency.unavailable", exc, dependency="redis")
            self.slots[stream].release()
            clear_context()

    def spawn(self, stream: str, message_id: str, fields: dict) -> None:
        task = asyncio.create_task(self.handle(stream, message_id, fields))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def heartbeat(self) -> None:
        while not self.stopping.is_set():
            await beat(get_redis(), "worker", self.name, concurrency=CONCURRENCY + AI_CONCURRENCY,
                       running=len(self.tasks))
            try:
                await asyncio.wait_for(self.stopping.wait(), timeout=HEARTBEAT_EVERY)
            except TimeoutError:
                pass

    async def run(self) -> None:
        emit("system.startup", instance=self.name, concurrency=CONCURRENCY, ai_concurrency=AI_CONCURRENCY)
        pulse = asyncio.create_task(self.heartbeat())
        try:
            await asyncio.gather(self.consume(queue.STREAM), self.consume(queue.AI_STREAM))
        finally:
            pulse.cancel()
        # Finish what is running; unfinished jobs are redelivered to another worker.
        if self.tasks:
            await asyncio.wait(self.tasks, timeout=60)
        emit("system.shutdown", instance=self.name)

    async def consume(self, stream: str) -> None:
        """One queue: a job per free slot, jobs abandoned by a dead worker first."""
        r = get_redis()
        reader = blocking_redis(READ_BLOCK_MS)
        slots = self.slots[stream]
        try:
            while not self.stopping.is_set():
                await slots.acquire()
                spawned = False
                try:
                    await queue.ensure_group(r, stream)
                    _, claimed, _ = await r.xautoclaim(stream, queue.GROUP, self.name,
                                                       min_idle_time=queue.CLAIM_IDLE_MS, count=1)
                    if claimed:
                        self.spawn(stream, *claimed[0])
                        spawned = True
                        continue
                    resp = await reader.xreadgroup(queue.GROUP, self.name, {stream: ">"}, count=1, block=READ_BLOCK_MS)
                    if resp:
                        _, messages = resp[0]
                        self.spawn(stream, *messages[0])
                        spawned = True
                except RedisError as exc:
                    emit_error("system.dependency.unavailable", exc, dependency="redis")
                    try:
                        await asyncio.wait_for(self.stopping.wait(), timeout=5)
                    except TimeoutError:
                        pass
                finally:
                    if not spawned:
                        slots.release()
        finally:
            await reader.aclose()


async def main() -> None:
    configure_logging("worker")
    worker = Worker()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, worker.stopping.set)
    try:
        await worker.run()
    finally:
        await close_redis()
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
