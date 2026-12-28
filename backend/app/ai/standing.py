"""Which run of an alarm's investigation stands: the newest one, leaving out the follow-ups that failed. A follow-up
that did not get to a verdict (stopped, a limit reached, a worker restarted) takes nothing away from the verdict it
was to continue: that verdict is still the one shown and decided on, and the request can be sent again."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import and_, func, not_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.sql.elements import ColumnElement

from app.models import AiRun, Case


def failed_follow_up() -> ColumnElement[bool]:
    return and_(AiRun.question.is_not(None), AiRun.status == "failed")


def counts() -> ColumnElement[bool]:
    """For the queues and the counters: the runs an alarm's latest is chosen among. A failed follow-up counts only
    while it waits for an analyst (`needs_analyst`: see `state_when_failed`)."""
    return not_(and_(failed_follow_up(), AiRun.review_state.is_(None)))


def of(alarm_id: uuid.UUID, case_id: uuid.UUID | None) -> ColumnElement[bool]:
    """The runs a verdict is chosen among: those of the case, whichever alarm they are about; or the alarm's own."""
    return AiRun.case_id == case_id if case_id is not None else and_(AiRun.alarm_id == alarm_id, AiRun.case_id.is_(None))


def of_row(row: Any) -> ColumnElement[bool]:
    """`of`, for the alarm or the case of the outer query, in a list. An alarm has also the verdict of its case when that is
    about it, so that a verdict to decide on is in the alarm queue too, once."""
    return AiRun.case_id == row.id if row is Case else AiRun.alarm_id == row.id


async def latest(db: AsyncSession, alarm_id: uuid.UUID | None = None, case_id: uuid.UUID | None = None) -> AiRun | None:
    """The run that stands for the case, or for the alarm alone, as it is in the database now."""
    return await db.scalar(select(AiRun).where(of(alarm_id, case_id), AiRun.kind == "investigation", counts())
                           .order_by(AiRun.created_at.desc()).limit(1).execution_options(populate_existing=True))


async def before(db: AsyncSession, run: AiRun) -> AiRun | None:
    """The run of the same investigation that stood when `run` started."""
    return await db.scalar(select(AiRun).where(
        AiRun.investigation_id == run.investigation_id, AiRun.id != run.id, AiRun.created_at <= run.created_at,
        not_(failed_follow_up())).order_by(AiRun.created_at.desc()).limit(1))


async def rejected_for(db: AsyncSession, alarm_id: uuid.UUID, case_id: uuid.UUID | None, reason: str,
                       until: datetime | None = None) -> AiRun | None:
    """The verdict of the case, or of the alarm alone, that was rejected with this reason, when it is the last one
    (`until`: as of then): a run with that text is a new investigation started by the rejection (or that one, tried
    again), not a follow-up."""
    query = select(AiRun).where(of(alarm_id, case_id), AiRun.kind == "investigation", not_(failed_follow_up()))
    if until is not None:
        query = query.where(AiRun.created_at < until)
    last = await db.scalar(query.order_by(AiRun.created_at.desc()).limit(1))
    if last is None or last.review_state != "rejected" or (last.review_reason or "").strip() != reason.strip():
        return None
    return last


async def state_when_failed(db: AsyncSession, run: AiRun, error_code: str | None) -> str | None:
    """The review state of a run that failed: work for an analyst, unless an analyst already knows. They do when they
    stopped it, or when they asked for it on a verdict that still stands; not after a rejection (no verdict is left),
    nor when the platform started it (alarms joined the case)."""
    if error_code == "stopped":
        return None
    if run.question and run.trigger == "manual":
        previous = await before(db, run)
        if previous is not None and previous.review_state != "rejected":
            return None
    return "needs_analyst"


async def settle(db: AsyncSession, investigation_id: uuid.UUID | None) -> None:
    """An analyst decided on the verdict: the follow-ups that failed no longer wait for one."""
    await db.execute(update(AiRun).where(AiRun.investigation_id == investigation_id, failed_follow_up(),
                                         AiRun.review_state == "needs_analyst").values(review_state=None))


async def release(db: AsyncSession, alarm_ids: list[uuid.UUID]) -> None:
    """Alarms that leave their case: the verdict they have of their own, held for the case's (`in_case`), is theirs to
    decide, if it is still their last."""
    for alarm_id in alarm_ids:
        last = await latest(db, alarm_id)
        if last is not None and last.review_state == "in_case":
            verdict = (last.result or {}).get("verdict") or {}
            await db.execute(update(AiRun).where(AiRun.id == last.id, AiRun.review_state == "in_case").values(
                review_state="needs_analyst" if verdict.get("needs_analyst", True) else "awaiting", version=AiRun.version + 1))


async def hold(db: AsyncSession, alarm_ids: list[uuid.UUID]) -> None:
    """The reverse of `release`: alarms in a case, whose verdict decides them."""
    for alarm_id in alarm_ids:
        last = await latest(db, alarm_id)
        if last is not None:
            await db.execute(update(AiRun).where(AiRun.id == last.id, AiRun.review_state.in_(("awaiting", "needs_analyst")))
                             .values(review_state="in_case", version=AiRun.version + 1))


async def adopt(db: AsyncSession, case_id: uuid.UUID, alarm_id: uuid.UUID) -> bool:
    """An alarm that joins a case with no investigation yet brings its own, going on or decided on: it is the case's from
    then on. False when the case has one, or the alarm none."""
    if await db.scalar(select(AiRun.id).where(AiRun.case_id == case_id).limit(1)):
        return False
    last = await latest(db, alarm_id)
    if last is None:
        return False
    await db.execute(update(AiRun).where(AiRun.investigation_id == last.investigation_id, AiRun.alarm_id == alarm_id,
                                         AiRun.kind == "investigation").values(case_id=case_id))
    return True


async def give_back(db: AsyncSession, case_id: uuid.UUID, alarm_id: uuid.UUID | None = None) -> None:
    """The investigations of the case go back to the alarms they are about: those about `alarm_id`, which left the case;
    without it, all of them, as the case ends. One going on gives way to that of its alarm alone, never two at once."""
    own = aliased(AiRun)
    mine = (AiRun.case_id == case_id, *([AiRun.alarm_id == alarm_id] if alarm_id is not None else []))
    await db.execute(update(AiRun).where(*mine, AiRun.status.in_(("queued", "running")), select(own.id).where(
        own.alarm_id == AiRun.alarm_id, own.case_id.is_(None), own.status.in_(("queued", "running"))).exists()).values(
        status="failed", error_code="stopped", error_message="The alarm left its case.", finished_at=func.now(),
        review_state=None).execution_options(synchronize_session=False))
    await db.execute(update(AiRun).where(*mine).values(case_id=None).execution_options(synchronize_session=False))
