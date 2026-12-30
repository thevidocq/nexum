"""Live control of a running AI run, through Redis: an analyst's request to stop it, and what it is doing now.

The worker that holds the run watches the stop request and cancels the run's task (a model call or a wait on Mentis
in flight ends at once); the API reads the activity to show the analyst what the run is waiting for. Both keys
expire on their own: a worker that dies leaves nothing behind for long.
"""

import json
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from redis.exceptions import RedisError
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import standing
from app.cases.locks import lock_with_case
from app.core.logging import emit, emit_error
from app.core.redis import get_redis
from app.models import AiRun
from app.services import history

TTL_S = 3600
ALIVE_TTL_S = 60  # a running run's lease, renewed every few seconds by the worker that holds it
ACTIVITIES = ("model", "mentis", "query", "lookup", "check")


def _stop_key(run_id: uuid.UUID) -> str:
    return f"nexum:run:{run_id}:stop"


def _activity_key(run_id: uuid.UUID) -> str:
    return f"nexum:run:{run_id}:activity"


def _alive_key(run_id: uuid.UUID) -> str:
    return f"nexum:run:{run_id}:alive"


# The worker's side of the channel is best effort: a Redis outage never ends a run in flight or loses its result.
# Without the lease the run may be ended as interrupted (the worker's late result is then discarded).


async def renew(run_id: uuid.UUID) -> None:
    """The worker holds the run: a run without a lease for ALIVE_TTL_S was lost (worker stopped or restarted)."""
    try:
        await get_redis().set(_alive_key(run_id), "1", ex=ALIVE_TTL_S)
    except RedisError as exc:
        emit_error("system.dependency.unavailable", exc, dependency="redis")


async def alive(run_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    if not run_ids:
        return set()
    values = await get_redis().mget([_alive_key(r) for r in run_ids])
    return {r for r, v in zip(run_ids, values, strict=True) if v}


async def request_stop(run_id: uuid.UUID, by: str) -> None:
    await get_redis().set(_stop_key(run_id), by[:200], ex=TTL_S)


async def stop_requested(run_id: uuid.UUID) -> str | None:
    """Who asked to stop the run, or None."""
    try:
        value = await get_redis().get(_stop_key(run_id))
    except RedisError as exc:
        emit_error("system.dependency.unavailable", exc, dependency="redis")
        return None
    return value.decode() if isinstance(value, bytes) else value


async def set_activity(run_id: uuid.UUID, kind: str, detail: str | None = None) -> None:
    try:
        await get_redis().set(_activity_key(run_id), json.dumps(
            {"kind": kind, "detail": (detail or "")[:200] or None, "since": time.time()}), ex=TTL_S)
    except RedisError as exc:
        emit_error("system.dependency.unavailable", exc, dependency="redis")


async def clear(run_id: uuid.UUID) -> None:
    try:
        await get_redis().delete(_activity_key(run_id), _stop_key(run_id), _alive_key(run_id))
    except RedisError as exc:  # the keys expire on their own
        emit_error("system.dependency.unavailable", exc, dependency="redis")


async def activities(run_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, Any]]:
    """What each of these runs is doing now: {kind, detail, since (epoch s)}."""
    if not run_ids:
        return {}
    try:
        values = await get_redis().mget([_activity_key(r) for r in run_ids])
    except RedisError as exc:  # the investigation is shown without it
        emit_error("system.dependency.unavailable", exc, dependency="redis")
        return {}
    out: dict[uuid.UUID, dict[str, Any]] = {}
    for run_id, raw in zip(run_ids, values, strict=True):
        if raw:
            try:
                out[run_id] = json.loads(raw)
            except ValueError:
                continue
    return out


async def end_running_steps(db: AsyncSession, run_id, error_code: str) -> None:  # noqa: ANN001
    """Steps still waiting (a consultation of Mentis) when their run ends: they end as failed, with the run's
    reason. In the caller's transaction."""
    from app.models.investigation import InvestigationStep  # the models import nothing of the AI layer
    await db.execute(update(InvestigationStep).where(
        InvestigationStep.run_id == run_id, InvestigationStep.status == "running").values(
        status="failed", data=InvestigationStep.data.op("||")(func.jsonb_build_object("error_code", error_code))))


async def recover_lost(db: AsyncSession, older_than_s: int = 120) -> dict[str, int]:
    """Runs still marked running that no worker holds (the worker was stopped or restarted mid-run) end as
    'interrupted', so that the analyst sees it, in the timeline too, and can start again (scheduler, platform session).
    One transaction each, with the locks in the order of the end of a run (app.cases.locks): its worker may be alive and
    ending it now, and a run that has to wait does not hold back the others."""
    cutoff = datetime.now(UTC) - timedelta(seconds=older_than_s)
    running = list((await db.scalars(select(AiRun.id).where(
        AiRun.status == "running", AiRun.started_at < cutoff))).all())
    held = await alive(running)
    lost = 0
    for run_id in running:
        if run_id in held or (run := await db.get(AiRun, run_id)) is None:
            continue
        await lock_with_case(db, run.alarm_id, run.case_id)
        # A follow-up that failed is left out of every list unless it waits for an analyst (app.ai.standing).
        state = await standing.state_when_failed(db, run, "interrupted") if run.question else None
        res = await db.execute(update(AiRun).where(AiRun.id == run_id, AiRun.status == "running").values(
            status="failed", error_code="interrupted", error_message="The worker stopped during the run.",
            finished_at=datetime.now(UTC), review_state=state))
        if res.rowcount == 1:
            history.ai_failed(db, run, "interrupted")
            await end_running_steps(db, run_id, "interrupted")
        await db.commit()
        if res.rowcount == 1:
            lost += 1
            emit("ai.run.interrupted", run_id=str(run_id), kind=run.kind)
    return {"interrupted": lost}
