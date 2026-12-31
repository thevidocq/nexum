"""Which alarms of a case its investigation has already been given to assess: they are never asked about again on its own."""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AiRun, Alarm, Case, JournalEntry


def in_chain(chain: dict | None) -> set[str]:
    """The alarms a run was given, even when the model said nothing of them."""
    return {str(x) for x in ((chain or {}).get("assessed") or []) + ((chain or {}).get("offered") or [])}


def decided(chain: dict | None) -> set[str]:
    """The alarms a verdict says something of: those of its case, and one of another case it left out, whose case was
    merged into this one since."""
    return {str(x) for x in (chain or {}).get("assessed") or []} | {
        str(x["alarm_id"]) for x in (chain or {}).get("left_out") or [] if x.get("alarm_id")}


async def seen(db: AsyncSession, case: Case) -> set[str]:
    """By every run of the case's current investigation; a rejected verdict opens them all again."""
    current = select(AiRun.investigation_id).where(AiRun.case_id == case.id, AiRun.kind == "investigation") \
        .order_by(AiRun.created_at.desc()).limit(1).scalar_subquery()
    out: set[str] = set()
    for state, chain in (await db.execute(
            select(AiRun.review_state, AiRun.result["verdict"]["chain"]).where(
                AiRun.case_id == case.id, AiRun.investigation_id == current, AiRun.status == "succeeded")
            .order_by(AiRun.created_at.desc()))).all():
        if state == "rejected":
            break
        out |= in_chain(chain)
    return out


async def joined_since(db: AsyncSession, case: Case, when: datetime, reason: str | None = None) -> set[uuid.UUID]:
    """The alarms of the case that joined it after `when`, by their timeline; `reason`: only those that joined for it."""
    why = [JournalEntry.details["reason"].astext == reason] if reason else []
    return set((await db.scalars(select(JournalEntry.alarm_id).join(Alarm, Alarm.id == JournalEntry.alarm_id).where(
        Alarm.case_id == case.id, JournalEntry.created_at > when, JournalEntry.details["event"].astext == "case_joined",
        JournalEntry.details["case_id"].astext == str(case.id), *why))).all())
