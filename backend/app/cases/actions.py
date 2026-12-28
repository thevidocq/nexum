"""What an analyst does on a case as a whole, from its page. A case has no owner, state or outcome of its own: they are
those of its lead alarm, so an action on the case is one on its open alarms, all or none. The alarms that repeat another
follow it. The timeline of a case is that of its alarms."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cases import service
from app.cases.locks import alarms_in, lock_cases, lock_series
from app.core.errors import Conflict, Invalid
from app.core.permissions import Perm
from app.domain.alarm_states import OPEN_STATES
from app.models import Alarm, Case, JournalEntry
from app.services import alarms
from app.services.context import Actor

ACTIONS = ("take", "assign", "release", "state", "close")


async def open_alarms(db: AsyncSession, case: Case) -> list[Alarm]:
    """The open alarms of the case, its lead last: the last alarm closed leads a closed case, which keeps its verdict."""
    return list((await db.scalars(
        select(Alarm).where(Alarm.case_id == case.id, Alarm.state.in_(OPEN_STATES), Alarm.duplicate_of.is_(None))
        .order_by(Alarm.id == case.lead_alarm_id, Alarm.id).execution_options(populate_existing=True))).all())


async def act(db: AsyncSession, actor: Actor, case_id: uuid.UUID, action: str, *, version: int,
              user_id: uuid.UUID | None = None, state: str | None = None, outcome: str | None = None,
              note: str = "") -> Case:
    """The action on every open alarm it is for (the caller commits): *take*, those of nobody (a colleague keeps
    theirs); *assign*, all; *release*, those of who is in charge of the case; *state*, those in the state of the case;
    *close*, all, with one outcome. `version`: the case as the analyst saw it, so none is closed unseen."""
    await service.get_case(db, actor, case_id)  # in the scope of the actor, before any lock
    await lock_cases(db, [case_id])  # the one lock order: app/cases/locks.py
    await lock_series(db, await alarms_in(db, [case_id]))
    case = await service.get_case(db, actor, case_id)
    await db.refresh(case)
    found = await open_alarms(db, case)
    lead = next((a for a in found if a.id == case.lead_alarm_id), found[-1] if found else None)
    if lead is None:
        raise Invalid("case_closed", "The case has no open alarms.")
    if action == "take":
        if lead.owner_id not in (None, actor.user_id):
            raise Conflict("ownership_conflict", "Another analyst took this case first.")
        for a in found:
            if a.owner_id is None:
                await alarms.take(db, actor, a.id)
    elif action == "assign":
        for a in found:
            if a.owner_id != user_id or a.id == lead.id:
                await alarms.assign(db, actor, a.id, user_id, a.version)
    elif action == "release":
        for a in [x for x in found if x.owner_id == lead.owner_id]:
            await alarms.release(db, actor, a.id, a.version)
    elif action == "state":
        for a in [x for x in found if x.state == lead.state and x.owner_id == lead.owner_id]:
            await alarms.change_state(db, actor, a.id, state or "", a.version, note)
    elif action == "close":
        if version != case.version:
            raise Conflict("version_conflict", "This case was changed meanwhile. Reload and try again.")
        if outcome == "duplicate":
            raise Invalid("invalid_outcome", "A case is no duplicate of an alarm.")
        for a in found:
            await alarms.close(db, actor, a.id, outcome or "", note, a.version, None)
    else:
        raise Invalid("invalid_bulk_action", "Unknown action.")
    await db.refresh(case)
    return case


async def journal(db: AsyncSession, actor: Actor, case_id: uuid.UUID) -> list[tuple[JournalEntry, str | None]]:
    """The timeline of the case: the entries of its alarms, newest first, each with the number of its alarm. Those that
    repeat another have their own on their page."""
    case = await service.get_case(db, actor, case_id)
    query = (select(JournalEntry, Alarm.external_ref).join(Alarm, Alarm.id == JournalEntry.alarm_id)
             .where(Alarm.case_id == case.id, Alarm.duplicate_of.is_(None)))
    if not actor.can(Perm.ALARM_HANDLE):  # viewers see what is meant for the organization
        query = query.where(JournalEntry.organization_visible.is_(True))
    return [(e, ref) for e, ref in (await db.execute(
        query.order_by(JournalEntry.created_at.desc(), JournalEntry.seq.desc()))).all()]


__all__ = ["ACTIONS", "act", "journal", "open_alarms"]
