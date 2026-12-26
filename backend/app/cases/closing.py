"""An approved verdict closes what it decided (docs/DESIGN.md, *Approval*; the guardrail `close_on_approval`): the alarm
and, for a case's lead, the case's other confirmed alarms, with the verdict's outcome. The case is closed when none of its
alarms is open: one that arrived after the investigation stays open, to verify, and leads it."""

import uuid

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.cases import duplicates
from app.cases.membership import alarm_label, relead
from app.domain.alarm_states import OPEN_STATES
from app.models import Alarm, Case, JournalEntry
from app.services import audit
from app.services.context import Actor, system_actor


async def confirmed_open(db: AsyncSession, alarm: Alarm) -> list[Alarm]:
    """The other open alarms confirmed in the alarm's case, by number: those the verdict of its lead decides."""
    if alarm.case_id is None:
        return []
    found = (await db.scalars(select(Alarm).where(
        Alarm.case_id == alarm.case_id, Alarm.case_status == "confirmed", Alarm.id != alarm.id,
        Alarm.duplicate_of.is_(None), Alarm.state.in_(OPEN_STATES)))).all()
    return sorted(found, key=lambda a: (len(a.external_ref or ""), a.external_ref or "", str(a.id)))  # #99 before #100


async def close(db: AsyncSession, alarm: Alarm, others: list[Alarm], outcome: str, label: str,
                actor: Actor | None) -> list[uuid.UUID]:
    """Close them in Nexum, each with its journal entry and audit record, and the alarms that repeat them. The case and
    the alarms are locked by the approval. Returns those closed: one closed meanwhile keeps its own outcome."""
    done: list[uuid.UUID] = []
    for a in [alarm, *others]:
        was = await db.scalar(select(Alarm.state).where(Alarm.id == a.id))
        owner = a.owner_id or (actor.user_id if actor else None)
        res = await db.execute(update(Alarm).where(Alarm.id == a.id, Alarm.state.in_(OPEN_STATES)).values(
            state="closed", outcome=outcome, closed_at=func.now(), owner_id=owner, version=Alarm.version + 1))
        if res.rowcount != 1:
            continue
        done.append(a.id)
        why = "Closed with the approval of its verdict." if a.id == alarm.id else \
            f"Closed with the approval of the verdict of {alarm_label(alarm)} (same case)."
        db.add(JournalEntry(tenant_id=a.tenant_id, alarm_id=a.id, author_id=actor.user_id if actor else None,
                            author_label=label, type="state_change", body=why,
                            details={"event": "closed", "from": was, "outcome": outcome, "approval": True,
                                     **({} if a.id == alarm.id else {"verdict_of": alarm_label(alarm)})}))
        await audit.record(db, actor or system_actor(), "alarm.closed", tenant_id=a.tenant_id, target_type="alarm",
                           target_id=a.id, target_label=(alarm_label(a) + " " + a.title[:200]).strip(),
                           changes={"state": [was, "closed"], "outcome": [None, outcome], "approved_by": label})
        # Those that repeat it never stay open behind a closed alarm, also where duplicates are not closed on their own.
        await duplicates.close_for(db, a, label, with_case=False, send=False, why=f"{alarm_label(a)} was closed")
    case = await db.get(Case, alarm.case_id) if done and alarm.case_id is not None else None
    if case is not None:
        await relead(db, case, actor)
    return done
