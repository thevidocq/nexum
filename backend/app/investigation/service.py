"""Starting and reading an alarm's investigations (the agent's runs and their trace)."""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import runs, standing
from app.cases import analyses
from app.core.errors import AppError, Invalid
from app.investigation import review
from app.models import AiRun, InvestigationStep, OutboxItem
from app.services.alarm_queries import get_alarm
from app.services.context import Actor
from app.sync import outbox


async def start(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID) -> AiRun:
    """An investigation of the alarm by the agent; refused while another AI run of the alarm is going on, and for an
    occurrence of a series (it follows the investigation of the series' original; separate it first)."""
    alarm = await get_alarm(db, actor, alarm_id)
    if alarm.duplicate_of is not None and alarm.state != "closed":
        raise Invalid("alarm_is_duplicate", "The alarm is an occurrence of another one: it follows that alarm's investigation.")
    return await runs.request(db, actor, alarm_id)


async def start_whole_case(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID) -> tuple[AiRun, list[uuid.UUID]]:
    """The investigation of a case from the beginning: its other alarms are investigated again too, those that have a
    verdict included (`start` keeps their verdicts). Returns its run and theirs, to hand to the workers."""
    run = await start(db, actor, alarm_id)
    return run, await analyses.plan(db, run, again=True)


MAX_BULK = 100


async def start_many(db: AsyncSession, actor: Actor, alarm_ids: list[uuid.UUID]) -> tuple[list[AiRun], dict[str, str]]:
    """Investigations of several alarms at once (the queue's selection). Each alarm is started on its own: one that
    cannot start (another AI run going on, not visible to the analyst) is skipped with its error code, the others
    go ahead. Returns the runs started and {alarm id: error code} for the skipped ones."""
    started: list[AiRun] = []
    skipped: dict[str, str] = {}
    for alarm_id in dict.fromkeys(alarm_ids):  # each once, in the order given
        try:
            async with db.begin_nested():
                started.append(await start(db, actor, alarm_id))
        except AppError as exc:
            skipped[str(alarm_id)] = exc.code
    return started, skipped


@dataclass
class Investigations:
    runs: list[tuple[AiRun, list[InvestigationStep]]]
    updates: dict[uuid.UUID, OutboxItem]  # the update sent (or to send) to the source, per run
    policy: str  # approval policy for source updates: approval | automatic | never
    source_accepts_updates: bool
    closes: str  # what an approval closes: source | nexum | off
    analyses: dict[uuid.UUID, list[dict]]  # per run of a case: the investigations of its other alarms


async def list_with_steps(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID) -> Investigations:
    """The alarm's investigation runs, newest first, each with its steps in order and its source update."""
    alarm = await get_alarm(db, actor, alarm_id)
    items = list((await db.scalars(select(AiRun).where(AiRun.alarm_id == alarm.id, AiRun.kind == "investigation")
                                   .order_by(AiRun.created_at.desc()).limit(50))).all())
    steps: dict[uuid.UUID, list[InvestigationStep]] = {r.id: [] for r in items}
    if items:
        for s in await db.scalars(select(InvestigationStep).where(InvestigationStep.run_id.in_(list(steps)))
                                  .order_by(InvestigationStep.run_id, InvestigationStep.seq)):
            steps[s.run_id].append(s)
    return Investigations(runs=[(r, steps[r.id]) for r in items],
                          updates=await outbox.for_runs(db, [r.id for r in items]),
                          policy=(await review.approval_policy(db, alarm))["source_updates"],
                          source_accepts_updates=await review.source_accepts_updates(db, alarm),
                          closes=await review.closes_on_approval(db, alarm),
                          analyses=await analyses.listed(db, [r.id for r in items if r.case_analyses]))


async def summaries(db: AsyncSession, alarm_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict]:
    """The latest investigation of each alarm, in a few words for the queue's *AI verdict* column: its status, its
    review state, and from the verdict the outcome, the confidence and the questions still open."""
    if not alarm_ids:
        return {}
    rows = (await db.scalars(select(AiRun).where(AiRun.kind == "investigation", AiRun.alarm_id.in_(alarm_ids),
                                                 standing.counts())
                             .ext(distinct_on(AiRun.alarm_id)).order_by(AiRun.alarm_id, AiRun.created_at.desc()))).all()
    out: dict[uuid.UUID, dict] = {}
    for run in rows:
        verdict = (run.result or {}).get("verdict") or {} if run.status == "succeeded" else {}
        questions = verdict.get("questions") or []
        out[run.alarm_id] = {
            "status": run.status, "review_state": run.review_state, "error_code": run.error_code,
            "outcome": verdict.get("outcome"), "confidence": verdict.get("confidence"),
            "open_questions": sum(1 for q in questions if q.get("status") in ("inconclusive", "unverified")),
        }
    return out

