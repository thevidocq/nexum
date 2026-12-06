"""Worker: consumes ingestion jobs from Redis Streams and runs connectors.

Several workers can run (`docker compose up --scale worker=N`); each processes up to
NEXUM_WORKER_CONCURRENCY jobs at a time.
"""

import asyncio
import os
import signal
import socket
import uuid

from redis.exceptions import RedisError

from app.core.db import dispose_engine
from app.core.logging import bind_context, clear_context, configure_logging, emit, emit_error
from app.core.redis import close_redis, get_redis
from app.ingestion import queue
from app.ingestion.runner import run_fetch

CONCURRENCY = int(os.environ.get("NEXUM_WORKER_CONCURRENCY", "4"))


class Worker:
    def __init__(self) -> None:
        self.name = f"{socket.gethostname()}:{os.getpid()}"
        self.stopping = asyncio.Event()
        self.slots = asyncio.Semaphore(CONCURRENCY)
        self.tasks: set[asyncio.Task] = set()

    async def handle(self, message_id: str, fields: dict) -> None:
        r = get_redis()
        connector_id = fields.get("connector_id", "")
        clear_context()
        bind_context(job_id=message_id, connector_id=connector_id)
        try:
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
                await r.xack(queue.STREAM, queue.GROUP, message_id)
                await r.delete(queue.queued_key(connector_id))
            except RedisError as exc:
                # Not acknowledged: the job is redelivered after CLAIM_IDLE_MS; processing is idempotent.
                emit_error("system.dependency.unavailable", exc, dependency="redis")
            self.slots.release()
            clear_context()

    def spawn(self, message_id: str, fields: dict) -> None:
        task = asyncio.create_task(self.handle(message_id, fields))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def run(self) -> None:
        emit("system.startup", instance=self.name, concurrency=CONCURRENCY)
        r = get_redis()
        while not self.stopping.is_set():
            try:
                await queue.ensure_group(r)
                await self.slots.acquire()
                # Jobs abandoned by a dead worker first, then new ones.
                _, claimed, _ = await r.xautoclaim(queue.STREAM, queue.GROUP, self.name,
                                                   min_idle_time=queue.CLAIM_IDLE_MS, count=1)
                if claimed:
                    self.spawn(*claimed[0])
                    continue
                resp = await r.xreadgroup(queue.GROUP, self.name, {queue.STREAM: ">"}, count=1, block=5000)
                if resp:
                    _, messages = resp[0]
                    self.spawn(*messages[0])
                else:
                    self.slots.release()
            except RedisError as exc:
                self.slots.release()
                emit_error("system.dependency.unavailable", exc, dependency="redis")
                try:
                    await asyncio.wait_for(self.stopping.wait(), timeout=5)
                except TimeoutError:
                    pass
        # Finish what is running; unfinished jobs are redelivered to another worker.
        if self.tasks:
            await asyncio.wait(self.tasks, timeout=60)
        emit("system.shutdown", instance=self.name)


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
