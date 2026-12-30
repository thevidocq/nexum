"""Requesting AI analyses (by an analyst or automatically) and reading their results."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

from redis.exceptions import RedisError
from sqlalchemy import exists, or_, select, tuple_, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import run_control, standing, turns, usage
from app.ai import settings as ai_settings
from app.ai.standing import ACTIVE
from app.cases.locks import lock_cases, lock_series
from app.core.db import session_scope
from app.core.errors import Conflict
from app.core.logging import emit_error
from app.core.redis import get_redis
from app.guardrails import rules as guardrail_rules
from app.ingestion import queue
from app.models import AiRun, AiSettings, Alarm, Case
from app.models.connectors import SEVERITIES
from app.services import audit, history, working
from app.services.alarm_queries import get_alarm
from app.services.context import Actor, system_actor

AUTO_WINDOW = timedelta(hours=1)
AUTO_BATCH = 50
AUTO_PAGE = 200
REQUEUE_AFTER = timedelta(minutes=2)


def now() -> datetime:
    return datetime.now(UTC)


async def enqueue(run_id: uuid.UUID) -> None:
    """Hand a run to the workers. Without Redis the run stays queued and the scheduler re-queues it."""
    try:
        await queue.enqueue_analysis(get_redis(), run_id)
    except RedisError as exc:
        emit_error("system.dependency.unavailable", exc, dependency="redis")


async def _gives_way(db: AsyncSession, actor: Actor, alarm: Alarm, run: AiRun) -> bool:
    """A run that starts on its own and waits because its organization is turned off (app.services.working) ends here when an
    analyst asks for an investigation, which runs all the same: it would hold the alarm's one place until then."""
    if run.status != "queued" or await turns.starts(run.id):
        return False
    ended = await db.execute(update(AiRun).where(AiRun.id == run.id, AiRun.status == "queued").values(
        status="failed", error_code="stopped", error_message=(actor.name or actor.label or "user")[:500],
        finished_at=now(), review_state=None))
    if ended.rowcount != 1:
        return False
    await audit.record(db, actor, "investigation.stopped", tenant_id=alarm.tenant_id, target_type="alarm",
                       target_id=alarm.id, target_label=((alarm.external_ref or "") + " " + alarm.title[:200]).strip(),
                       changes={"run_id": str(run.id), "state": "queued", "reason": "requested_by_analyst"})
    history.record(db, alarm.tenant_id, alarm.id, "investigation_stopped", actor=actor, run_id=str(run.id))
    return True


async def stop_all(by: str) -> tuple[int, int]:
    """Console: every investigation ends, of every tenant. Those queued end here, those running within seconds, by their
    worker. Returns how many were queued and running."""
    async with session_scope("platform") as db:
        going = (await db.execute(select(AiRun.alarm_id, AiRun.case_id).where(AiRun.status.in_(ACTIVE)))).all()
        await lock_cases(db, [case_id for _, case_id in going])  # before their runs (app/cases/locks.py)
        await lock_series(db, [alarm_id for alarm_id, _ in going])
        rows = (await db.scalars(select(AiRun).where(AiRun.status.in_(ACTIVE), AiRun.alarm_id.in_([a for a, _ in going]))
                                 .order_by(AiRun.id).with_for_update())).all()
        alarms = {a.id: a for a in (await db.scalars(select(Alarm).where(Alarm.id.in_([r.alarm_id for r in rows])))).all()}
        running = [r.id for r in rows if r.status == "running"]
        for r in rows:
            alarm, state = alarms[r.alarm_id], r.status
            if state == "queued":
                r.status, r.error_code, r.error_message = "failed", "stopped", by[:500]
                r.finished_at, r.review_state = now(), None
            await audit.record(db, system_actor(), "investigation.stopped", tenant_id=r.tenant_id, target_type="alarm",
                               target_id=alarm.id, target_label=((alarm.external_ref or "") + " " + alarm.title[:200]).strip(),
                               changes={"run_id": str(r.id), "state": state, "reason": by})
            history.record(db, r.tenant_id, alarm.id, "investigation_stopped", run_id=str(r.id))
        await db.commit()
    for run_id in running:
        await run_control.request_stop(run_id, by)
    return len(rows) - len(running), len(running)


async def _waits_for_room(db: AsyncSession, run: AiRun) -> bool:
    """Itself, or one of the investigations of its case's alarms."""
    return run.not_before is not None or await db.scalar(select(AiRun.id).where(
        AiRun.case_run_id == run.id, AiRun.status == "queued", AiRun.not_before.is_not(None)).limit(1)) is not None


async def request(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID, question: str | None = None,
                  case: Case | None = None) -> AiRun:
    """An investigation of the alarm by the agent, or (with `question`) an analyst's follow-up request on it. `case`: it is
    the case's, about this alarm of it."""
    kind = "investigation"
    alarm = await get_alarm(db, actor, alarm_id)
    case_id = case.id if case is not None else None
    busy = await db.scalar(select(AiRun).where(standing.of(alarm.id, case_id), AiRun.status.in_(("queued", "running"))).limit(1))
    if busy and busy.status == "queued" and await _waits_for_room(db, busy) and (
            over := await usage.exceeded(db, alarm.tenant_id, alarm.organization_id)):
        raise Conflict(over.code, "The usage limit is reached: the investigation waits for room.")  # its place is kept
    if busy and not await _gives_way(db, actor, alarm, busy):
        raise Conflict("ai_analysis_running", "An AI analysis of this alarm is already running.")
    conf = await ai_settings.resolve(db, alarm.tenant_id, alarm.organization_id)
    if conf.values["data"]["exclude_llm"]:
        raise Conflict("organization_excluded", "This organization is excluded from the language model.")
    # A follow-up continues the current investigation; without a question, or with the reason of a rejection, a new
    # investigation begins.
    run_id = uuid.uuid4()
    after_rejection = bool(question) and await standing.rejected_for(db, alarm.id, case_id, question or "") is not None
    current = await db.scalar(select(AiRun.investigation_id).where(
        standing.of(alarm.id, case_id), AiRun.kind == "investigation").order_by(AiRun.created_at.desc()).limit(1)) \
        if question and not after_rejection else None
    run = AiRun(id=run_id, tenant_id=alarm.tenant_id, organization_id=alarm.organization_id, alarm_id=alarm.id,
                mode=conf.mode, trigger="manual", status="queued", requested_by=actor.user_id, case_id=case_id,
                kind=kind, question=question, investigation_id=current or run_id,
                requested_label=actor.name or actor.label or "user")
    try:
        async with db.begin_nested():  # the database keeps one active run per alarm and per case (two requests at once)
            db.add(run)
            await db.flush()
    except IntegrityError as exc:
        raise Conflict("ai_analysis_running", "An AI analysis of this alarm is already running.") from exc
    await audit.record(db, actor, "ai.analysis.requested", tenant_id=alarm.tenant_id, target_type="alarm",
                       target_id=alarm.id, target_label=(alarm.external_ref or "") + " " + alarm.title[:200],
                       changes={"mode": conf.mode, "run_id": str(run.id), "kind": run.kind})
    # After a rejection the request is its reason, which the entry of the rejection already shows.
    history.record(db, alarm.tenant_id, alarm.id, "investigation_requested", "" if after_rejection else question or "",
                   actor=actor, run_id=str(run.id), **({"after_rejection": True} if after_rejection else {}))
    return run


async def _candidates(db: AsyncSession, since: datetime, holding: dict) -> AsyncIterator[tuple]:
    """The new alarms never investigated, oldest first, page after page: those left out (automatic analysis off, a rule)
    never keep the others from their turn."""
    after: tuple | None = None
    while True:
        rows = (await db.execute(
            select(Alarm.id, Alarm.tenant_id, Alarm.organization_id, Alarm.severity, Alarm.external_ref, Alarm.title,
                   Alarm.case_id, Alarm.created_at)
            .where(Alarm.created_at >= since, Alarm.state == "new", Alarm.duplicate_of.is_(None),  # duplicates follow
                   Alarm.organization_id.in_(working.organizations()),
                   # Grouped first (app.cases.grouping); a case is investigated as one, starting from one alarm.
                   Alarm.grouping_checked_at.is_not(None),
                   or_(Alarm.case_id.is_(None), exists().where(Case.id == Alarm.case_id, Case.main_alarm_id == Alarm.id)),
                   ~exists().where(AiRun.alarm_id == Alarm.id),
                   guardrail_rules.not_held(holding),
                   *([tuple_(Alarm.created_at, Alarm.id) > after] if after else []))
            .order_by(Alarm.created_at, Alarm.id).limit(AUTO_PAGE))).all()
        for row in rows:
            yield tuple(row)[:-1]
        if len(rows) < AUTO_PAGE:
            return
        after = (rows[-1].created_at, rows[-1].id)


async def queue_automatic(db: AsyncSession) -> dict:
    """Scheduler (platform scope): new alarms whose organization has automatic analysis on get a run; runs left
    queued (Redis was down, worker restarted) are handed to the workers again."""
    since = now() - AUTO_WINDOW
    rows = await db.scalars(select(AiSettings))
    by_owner: dict[tuple, AiSettings] = {(r.level, r.tenant_id, r.organization_id): r for r in rows}
    platform = by_owner.get(("platform", None, None))
    holding = await guardrail_rules.active_by_organization(db, guardrail_rules.NO_AUTOMATIC)
    created: list[uuid.UUID] = []
    async for alarm_id, tenant_id, org_id, severity, ref, title, case_id in _candidates(db, since, holding):
        conf = ai_settings.resolve_rows(platform, by_owner.get(("tenant", tenant_id, None)),
                                        by_owner.get(("organization", tenant_id, org_id)))
        auto = conf.values["automatic"]
        if not auto["enabled"] or conf.values["data"]["exclude_llm"] \
                or SEVERITIES.index(severity) > SEVERITIES.index(auto["min_severity"]):
            continue
        if await guardrail_rules.hold_automatic(db, holding.get(org_id, []), alarm_id, case_id):
            continue
        run_id = uuid.uuid4()
        run = AiRun(id=run_id, tenant_id=tenant_id, organization_id=org_id, alarm_id=alarm_id, mode=conf.mode,
                    trigger="automatic", status="queued", requested_label="automatic", kind="investigation",
                    investigation_id=run_id, case_id=case_id)
        try:
            async with db.begin_nested():  # a run started meanwhile (the case's investigation, an analyst)
                db.add(run)
                await db.flush()
                await audit.record(db, system_actor(), "ai.analysis.requested", tenant_id=tenant_id,
                                   target_type="alarm", target_id=alarm_id,
                                   target_label=((ref or "") + " " + title[:200]).strip(),
                                   changes={"mode": conf.mode, "run_id": str(run_id), "kind": "investigation",
                                            "trigger": "automatic"})
                history.record(db, tenant_id, alarm_id, "investigation_requested", run_id=str(run_id), automatic=True)
        except IntegrityError:
            continue
        created.append(run.id)
        if len(created) >= AUTO_BATCH:
            break
    stale = list((await db.scalars(select(AiRun.id).where(
        AiRun.status == "queued", AiRun.created_at < now() - REQUEUE_AFTER,
        turns.may_start()).limit(100))).all())
    await db.commit()
    for rid in created + stale:
        await enqueue(rid)
    return {"queued": len(created), "requeued": len(stale)}
