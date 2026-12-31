"""Starting and reading an alarm's investigations (the agent's runs and their trace)."""

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import runs, standing
from app.cases import analyses
from app.cases import service as case_service
from app.cases.membership import main_alarm, set_main
from app.core.errors import AppError, Invalid, NotFound
from app.investigation import review
from app.models import AiRun, Alarm, InvestigationStep, OutboxItem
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


async def start_case(db: AsyncSession, actor: Actor, case_id: uuid.UUID, *, question: str | None = None,
                     whole: bool = False) -> tuple[AiRun, list[uuid.UUID]]:
    """The investigation of a case, which gives its verdict: from its main alarm while that is open, else from its earliest
    open one. `question`: a request on the verdict it has, about the alarm that is about. `whole`: from the beginning, its
    alarms investigated again too, those that have a verdict included. Returns its run and theirs, for the workers."""
    case = await case_service.get_case(db, actor, case_id, for_update=True)  # before its run (app/cases/locks.py)
    latest = await standing.latest(db, case_id=case.id) if question else None
    if latest is not None and await db.scalar(select(Alarm.id).where(Alarm.id == latest.alarm_id, Alarm.case_id == case.id)):
        return await runs.request(db, actor, latest.alarm_id, question, case), []
    alarm = await main_alarm(db, case)  # also when the one the verdict is about has left the case
    if alarm is None:
        raise Invalid("case_closed", "The case has no open alarms.")
    run = await runs.request(db, actor, alarm.id, question, case)
    await set_main(db, case, alarm)
    return run, await analyses.plan(db, run, again=True) if whole else []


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
    updates: dict[uuid.UUID, list[tuple[OutboxItem, str | None]]]  # sent (or to send) to the source, per run
    policy: str  # approval policy for source updates: approval | automatic | never
    source_accepts_updates: bool
    closes: str  # what an approval closes: source | nexum | off
    analyses: dict[uuid.UUID, list[dict]]  # per run of a case: its alarms, with their investigations


async def list_with_steps(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID) -> Investigations:
    """The alarm's investigation runs, newest first, each with its steps in order and its source update; also those of its
    case that are about it."""
    return await _listed(db, await get_alarm(db, actor, alarm_id), AiRun.alarm_id == alarm_id)


async def with_steps(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID,
                     run_id: uuid.UUID) -> tuple[AiRun, list[InvestigationStep]]:
    """One investigation of the alarm with its steps: what a page asks again every moment while it runs."""
    alarm = await get_alarm(db, actor, alarm_id)
    run = await db.scalar(select(AiRun).where(AiRun.id == run_id, AiRun.alarm_id == alarm.id, AiRun.kind == "investigation"))
    if run is None:
        raise NotFound("investigation_not_found", "Investigation not found.")
    return run, list((await db.scalars(select(InvestigationStep).where(InvestigationStep.run_id == run.id)
                                       .order_by(InvestigationStep.seq))).all())


async def of_case(db: AsyncSession, actor: Actor, case_id: uuid.UUID) -> Investigations:
    """The investigations of the case, as `list_with_steps`."""
    case = await case_service.get_case(db, actor, case_id)
    alarm = await main_alarm(db, case)
    if alarm is None:
        return Investigations(runs=[], updates={}, policy="never", source_accepts_updates=False, closes="off", analyses={})
    return await _listed(db, alarm, AiRun.case_id == case.id)


async def _listed(db: AsyncSession, alarm: Alarm, which: Any) -> Investigations:
    items = list((await db.scalars(select(AiRun).where(which, AiRun.kind == "investigation")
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
                          analyses=await analyses.listed(db, items, steps))


async def summaries(db: AsyncSession, alarm_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict]:
    """The latest investigation of each alarm, in a few words for the queue's *AI verdict* column: its status, its
    review state, and from the verdict the outcome, the confidence and the questions still open. Of an alarm of a case, what
    it was found to be by itself; one that only the case's investigation is about has that, decided in the case."""
    rows = await _latest_of(db, AiRun.alarm_id, AiRun.alarm_id.in_(alarm_ids), standing.own())
    rest = [i for i in alarm_ids if i not in rows]
    in_case = await _latest_of(db, AiRun.alarm_id, AiRun.alarm_id.in_(rest), AiRun.case_id.is_not(None)) if rest else {}
    return {k: _in_short(r) for k, r in rows.items()} | {
        k: {**_in_short(r), "review_state": "in_case" if r.status == "succeeded" else r.review_state} for k, r in in_case.items()}


async def case_summaries(db: AsyncSession, case_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict]:
    """`summaries`, of the cases."""
    return {k: _in_short(r) for k, r in (await _latest_of(db, AiRun.case_id, AiRun.case_id.in_(case_ids))).items()}


async def _latest_of(db: AsyncSession, column: Any, *where: Any) -> dict[uuid.UUID, AiRun]:
    rows = await db.scalars(select(AiRun).where(AiRun.kind == "investigation", standing.counts(), *where)
                            .ext(distinct_on(column)).order_by(column, AiRun.created_at.desc()))
    return {getattr(r, column.key): r for r in rows.all()}


def _in_short(run: AiRun) -> dict[str, Any]:
    verdict = (run.result or {}).get("verdict") or {} if run.status == "succeeded" else {}
    return {"status": run.status, "review_state": run.review_state, "error_code": run.error_code,
            "outcome": verdict.get("outcome"), "confidence": verdict.get("confidence"),
            "open_questions": sum(1 for q in verdict.get("questions") or [] if q.get("status") in ("inconclusive", "unverified"))}
