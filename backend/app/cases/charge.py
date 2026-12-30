"""Who is in charge of a case and where it stands (docs/DESIGN.md, *A case of its own*). A case has its own owner, state
and outcome; its open alarms have the same, always: an analyst works on the case, whichever of its alarms they act on. The
alarms that repeat another follow their series and are not touched.

`align` is the only writer of the three on a case. Every change of an alarm's owner or state, and every change of who is
in a case, ends with it, in the same transaction and with the case locked (app/cases/locks.py)."""

import uuid
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.alarm_states import OPEN_STATES, state_after_take
from app.models import Alarm, Case, JournalEntry, User
from app.services import audit
from app.services.context import Actor, system_actor

WORKED = tuple(s for s in OPEN_STATES if s != "in_series")


async def open_alarms(db: AsyncSession, case_id: uuid.UUID) -> list[Alarm]:
    """The open alarms of the case, those that repeat another aside, as they are in the database now."""
    return list((await db.scalars(
        select(Alarm).where(Alarm.case_id == case_id, Alarm.state.in_(WORKED), Alarm.duplicate_of.is_(None))
        .order_by(Alarm.id).execution_options(populate_existing=True))).all())


async def _outcome(db: AsyncSession, case: Case) -> str | None:
    """Of a closed case: an attack when one of its alarms was, else the outcome of the last alarm closed; `duplicate` when
    all of them repeat others."""
    found = (await db.scalars(select(Alarm.outcome).where(Alarm.case_id == case.id, Alarm.outcome.is_not(None))
                              .order_by(Alarm.closed_at.desc().nulls_last(), Alarm.id))).all()
    own = [o for o in found if o != "duplicate"]
    return "true_positive_malicious" if "true_positive_malicious" in own else next(iter(own or found), None)


async def align(db: AsyncSession, case: Case, source: Alarm | None = None, *, actor: Actor | None = None,
                entry: dict[str, Any] | None = None) -> None:
    """The case and its open alarms with one owner and one state. `source`: the alarm that was just changed, which says
    them; none: the case does, or, when it has no owner, the first of its alarms that has one (a case that was closed
    follows the alarm that opens it). `entry`: the journal entry of what the analyst did (type, body, details), written
    on each alarm it reached; none: that the owner is the case's."""
    await db.refresh(case)
    alarms = await open_alarms(db, case.id)
    if not alarms:
        if case.state != "closed":
            # The last closed; of alarms that all repeat others, one of them. An empty case has nobody in charge.
            last = await db.scalar(select(Alarm).where(Alarm.case_id == case.id).order_by(
                Alarm.duplicate_of.is_not(None), Alarm.closed_at.desc().nulls_last(), Alarm.id).limit(1))
            if last is not None:
                await db.execute(update(Case).where(Case.id == case.id).values(
                    state="closed", outcome=await _outcome(db, case), closed_at=func.now(),
                    owner_id=case.owner_id or last.owner_id, updated_at=func.now()))
                await db.refresh(case)
        return
    if source is None and (case.state == "closed" or case.owner_id is None):
        source = next((a for a in alarms if a.owner_id is not None), alarms[0] if case.state == "closed" else None)
    owner = source.owner_id if source is not None else case.owner_id
    state = source.state if source is not None else case.state
    if owner is not None:
        state = state_after_take(state)
    active = source.owner_active_at if source is not None else await db.scalar(
        select(func.max(Alarm.owner_active_at)).where(Alarm.case_id == case.id, Alarm.owner_id == owner))
    if (case.owner_id, case.state, case.outcome) != (owner, state, None):
        await db.execute(update(Case).where(Case.id == case.id).values(
            owner_id=owner, state=state, outcome=None, closed_at=None, updated_at=func.now()))
        await db.refresh(case)
    behind = [a for a in alarms if (a.owner_id, a.state) != (owner, state)]
    late = [a.id for a in alarms if a not in behind and owner is not None and a.owner_active_at != active]
    if late:
        await db.execute(update(Alarm).where(Alarm.id.in_(late)).values(owner_active_at=active))
    if not behind:
        return
    label = f"CASE-{case.number}"
    names = {u.id: u.display_name for u in (await db.scalars(select(User).where(
        User.id.in_({x for x in (owner, *(a.owner_id for a in behind)) if x})))).all()}
    for a in behind:
        was_owner, was_state = a.owner_id, a.state
        await db.execute(update(Alarm).where(Alarm.id == a.id).values(
            owner_id=owner, state=state, owner_active_at=(active or func.now()) if owner else None,
            acknowledged_at=func.coalesce(Alarm.acknowledged_at, func.now()) if owner else Alarm.acknowledged_at,
            version=Alarm.version + 1, updated_at=func.now()))
        if entry is not None:
            written = {**entry, "details": {**entry["details"], **(
                {"from_state": was_state, "to_state": state} if "to_state" in entry["details"] else {})}}
        elif was_owner != owner:
            written = {"type": "enrichment",
                       "body": f"Owner: {names.get(owner, '?') if owner else 'none'}, the owner of case {label}"
                               + (f" (was {names.get(was_owner, '?')})." if was_owner else "."),
                       "details": {"event": "owner_from_case", "case": label, "from": str(was_owner) if was_owner else None,
                                   "to": str(owner) if owner else None}}
        else:
            written = {"type": "state_change", "body": f"{was_state} -> {state}, as case {label}",
                       "details": {"event": "state_changed", "from": was_state, "to": state, "note": False}}
        db.add(JournalEntry(tenant_id=a.tenant_id, alarm_id=a.id, author_id=actor.user_id if actor else None,
                            author_label=(actor.name or actor.label or "system") if actor and entry is not None else "Nexum",
                            **written))
    await audit.record(db, actor or system_actor(), "case.alarms.aligned", tenant_id=case.tenant_id, target_type="case",
                       target_id=case.id, target_label=label,
                       changes={"owner_id": str(owner) if owner else None, "state": state,
                                "alarms": [str(a.id) for a in behind]})
    for a in behind:
        await db.refresh(a)


async def align_of(db: AsyncSession, alarm: Alarm, *, changed: bool = True, actor: Actor | None = None,
                   entry: dict[str, Any] | None = None) -> None:
    """`align` for the alarm's case, when it is in one. `changed`: the alarm says the owner and the state."""
    case = await db.get(Case, alarm.case_id) if alarm.case_id is not None and alarm.duplicate_of is None else None
    if case is not None:
        await align(db, case, alarm if changed else None, actor=actor, entry=entry)


__all__ = ["align", "align_of", "open_alarms"]
