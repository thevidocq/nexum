"""Which run of an alarm's investigation stands: the newest one, leaving out the follow-ups that failed. A follow-up
that did not get to a verdict (stopped, a limit reached, a worker restarted) takes nothing away from the verdict it
was to continue: that verdict is still the one shown and decided on, and the request can be sent again."""

import uuid
from datetime import datetime

from sqlalchemy import and_, not_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.models import AiRun


def failed_follow_up() -> ColumnElement[bool]:
    return and_(AiRun.question.is_not(None), AiRun.status == "failed")


def counts() -> ColumnElement[bool]:
    """For the queues and the counters: the runs an alarm's latest is chosen among. A failed follow-up counts only
    while it waits for an analyst (`needs_analyst`: see `state_when_failed`)."""
    return not_(and_(failed_follow_up(), AiRun.review_state.is_(None)))


async def before(db: AsyncSession, run: AiRun) -> AiRun | None:
    """The run of the same investigation that stood when `run` started."""
    return await db.scalar(select(AiRun).where(
        AiRun.investigation_id == run.investigation_id, AiRun.id != run.id, AiRun.created_at <= run.created_at,
        not_(failed_follow_up())).order_by(AiRun.created_at.desc()).limit(1))


async def rejected_for(db: AsyncSession, alarm_id: uuid.UUID, reason: str, until: datetime | None = None) -> AiRun | None:
    """The alarm's verdict that was rejected with this reason, when it is the last one (`until`: as of then): a run
    with that text is a new investigation started by the rejection (or that one, tried again), not a follow-up."""
    query = select(AiRun).where(AiRun.alarm_id == alarm_id, AiRun.kind == "investigation", not_(failed_follow_up()))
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
    """Alarms that leave their case, or now lead it: the verdict of the analysis made for the case (`in_case`) is theirs
    to decide, if it is still their last."""
    for alarm_id in alarm_ids:
        last = await db.scalar(select(AiRun).where(AiRun.alarm_id == alarm_id, AiRun.kind == "investigation", counts())
                               .order_by(AiRun.created_at.desc()).limit(1))
        if last is not None and last.review_state == "in_case":
            verdict = (last.result or {}).get("verdict") or {}
            await db.execute(update(AiRun).where(AiRun.id == last.id, AiRun.review_state == "in_case").values(
                review_state="needs_analyst" if verdict.get("needs_analyst", True) else "awaiting", version=AiRun.version + 1))


async def hold(db: AsyncSession, alarm_ids: list[uuid.UUID]) -> None:
    """The reverse of `release`: alarms in a case again, whose verdict decides them."""
    for alarm_id in alarm_ids:
        last = await db.scalar(select(AiRun).where(AiRun.alarm_id == alarm_id, AiRun.kind == "investigation", counts())
                               .order_by(AiRun.created_at.desc()).limit(1).execution_options(populate_existing=True))
        if last is not None and last.trigger == "case":
            await db.execute(update(AiRun).where(AiRun.id == last.id, AiRun.review_state.in_(("awaiting", "needs_analyst")))
                             .values(review_state="in_case", version=AiRun.version + 1))
