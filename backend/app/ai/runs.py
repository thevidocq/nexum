"""Requesting AI analyses (by an analyst or automatically) and reading their results."""

import uuid
from datetime import UTC, datetime, timedelta

from redis.exceptions import RedisError
from sqlalchemy import delete, exists, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import settings as ai_settings
from app.core.errors import Conflict, Invalid, NotFound
from app.core.logging import emit_error
from app.core.redis import get_redis
from app.ingestion import queue
from app.models import AiRun, AiRunFeedback, AiSettings, Alarm
from app.models.connectors import SEVERITIES
from app.services import audit
from app.services.alarm_queries import get_alarm
from app.services.context import Actor

AUTO_WINDOW = timedelta(hours=1)
AUTO_BATCH = 50
REQUEUE_AFTER = timedelta(minutes=2)


def now() -> datetime:
    return datetime.now(UTC)


async def enqueue(run_id: uuid.UUID) -> None:
    """Hand a run to the workers. Without Redis the run stays queued and the scheduler re-queues it."""
    try:
        await queue.enqueue_analysis(get_redis(), run_id)
    except RedisError as exc:
        emit_error("system.dependency.unavailable", exc, dependency="redis")


async def request(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID, question: str | None = None, *,
                  kind: str | None = None) -> AiRun:
    """An analysis of the alarm, (with `question`) an analyst's question in its AI assistant, or (kind
    "investigation") an investigation by the agent."""
    kind = kind or ("question" if question else "analysis")
    alarm = await get_alarm(db, actor, alarm_id)
    busy = await db.scalar(select(AiRun.id).where(AiRun.alarm_id == alarm.id, AiRun.status.in_(("queued", "running"))))
    if busy:
        raise Conflict("ai_analysis_running", "An AI analysis of this alarm is already running.")
    conf = await ai_settings.resolve(db, alarm.tenant_id, alarm.organization_id)
    run = AiRun(tenant_id=alarm.tenant_id, organization_id=alarm.organization_id, alarm_id=alarm.id, mode=conf.mode,
                trigger="manual", status="queued", requested_by=actor.user_id,
                kind=kind, question=question if kind != "analysis" else None,
                requested_label=actor.name or actor.label or "user")
    db.add(run)
    await db.flush()
    await audit.record(db, actor, "ai.analysis.requested", tenant_id=alarm.tenant_id, target_type="alarm",
                       target_id=alarm.id, target_label=(alarm.external_ref or "") + " " + alarm.title[:200],
                       changes={"mode": conf.mode, "run_id": str(run.id), "kind": run.kind})
    return run


async def list_runs(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID) -> list[AiRun]:
    """The alarm's analyses and questions (investigations: app.investigation.service), newest first; each carries
    `feedback`, the requesting analyst's own judgement of it."""
    alarm = await get_alarm(db, actor, alarm_id)
    items = list((await db.scalars(select(AiRun).where(AiRun.alarm_id == alarm.id, AiRun.kind != "investigation")
                                   .order_by(AiRun.created_at.desc()).limit(100))).all())
    mine: dict[uuid.UUID, int] = {}
    if items and actor.user_id:
        mine = dict((await db.execute(select(AiRunFeedback.run_id, AiRunFeedback.value).where(
            AiRunFeedback.user_id == actor.user_id, AiRunFeedback.run_id.in_([r.id for r in items])))).all())
    for r in items:
        r.feedback = mine.get(r.id)  # type: ignore[attr-defined]
    return items


async def set_feedback(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID, run_id: uuid.UUID, value: int | None) -> None:
    """The analyst's judgement of a finished reply: 1 helpful, -1 not helpful, None takes it back. One per analyst
    and reply; an upsert, so two clicks at once leave one row."""
    alarm = await get_alarm(db, actor, alarm_id)
    run = await db.scalar(select(AiRun).where(AiRun.id == run_id, AiRun.alarm_id == alarm.id))
    if run is None:
        raise NotFound("ai_run_not_found", "AI reply not found.")
    if run.status != "succeeded":
        raise Invalid("ai_feedback_unfinished", "Only a finished reply can be rated.")
    if value is None:
        await db.execute(delete(AiRunFeedback).where(AiRunFeedback.run_id == run.id, AiRunFeedback.user_id == actor.user_id))
    else:
        stmt = insert(AiRunFeedback).values(id=uuid.uuid4(), tenant_id=alarm.tenant_id, run_id=run.id,
                                            user_id=actor.user_id, value=value)
        await db.execute(stmt.on_conflict_do_update(constraint="uq_ai_run_feedback_run_id_user_id",
                                                    set_={"value": value, "updated_at": now()}))
    await audit.record(db, actor, "ai.feedback.saved", tenant_id=alarm.tenant_id, target_type="alarm",
                       target_id=alarm.id, target_label=(alarm.external_ref or "") + " " + alarm.title[:200],
                       changes={"run_id": str(run.id), "value": value})


async def queue_automatic(db: AsyncSession) -> dict:
    """Scheduler (platform scope): new alarms whose organization has automatic analysis on get a run; runs left
    queued (Redis was down, worker restarted) are handed to the workers again."""
    since = now() - AUTO_WINDOW
    rows = await db.scalars(select(AiSettings))
    by_owner: dict[tuple, AiSettings] = {(r.level, r.tenant_id, r.organization_id): r for r in rows}
    platform = by_owner.get(("platform", None, None))
    candidates = (await db.execute(
        select(Alarm.id, Alarm.tenant_id, Alarm.organization_id, Alarm.severity)
        .where(Alarm.created_at >= since, Alarm.state == "new", Alarm.duplicate_of.is_(None),  # duplicates follow
               ~exists().where(AiRun.alarm_id == Alarm.id))
        .order_by(Alarm.created_at).limit(AUTO_BATCH * 4))).all()
    created: list[uuid.UUID] = []
    for alarm_id, tenant_id, org_id, severity in candidates:
        conf = ai_settings.resolve_rows(platform, by_owner.get(("tenant", tenant_id, None)),
                                        by_owner.get(("organization", tenant_id, org_id)))
        auto = conf.values["automatic"]
        if not auto["enabled"] or SEVERITIES.index(severity) > SEVERITIES.index(auto["min_severity"]):
            continue
        run = AiRun(tenant_id=tenant_id, organization_id=org_id, alarm_id=alarm_id, mode=conf.mode,
                    trigger="automatic", status="queued", requested_label="automatic", kind=auto["kind"])
        db.add(run)
        await db.flush()
        created.append(run.id)
        if len(created) >= AUTO_BATCH:
            break
    stale = list((await db.scalars(select(AiRun.id).where(AiRun.status == "queued",
                                                          AiRun.created_at < now() - REQUEUE_AFTER).limit(100))).all())
    await db.commit()
    for rid in created + stale:
        await enqueue(rid)
    return {"queued": len(created), "requeued": len(stale)}
