"""What an analyst does on a case, from its page. The timeline of a case is that of its alarms."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cases import charge, service
from app.cases.locks import alarms_in, lock_cases, lock_series
from app.core.errors import Conflict, Invalid
from app.core.permissions import Perm
from app.models import Alarm, Case, JournalEntry
from app.services import alarms
from app.services.context import Actor
from app.sync import outbox

ACTIONS = ("take", "assign", "release", "state", "close", "reopen")


async def act(db: AsyncSession, actor: Actor, case_id: uuid.UUID, action: str, *, version: int | None = None,
              user_id: uuid.UUID | None = None, state: str | None = None, outcome: str | None = None,
              note: str = "") -> Case:
    """Take, assign, release, move, close or reopen the case (the caller commits). Its owner and state are those of all its open
    alarms (app.cases.charge), so the first four are done on one of them and reach the others; closing closes each of them
    with one outcome. `version`: the case as the analyst saw it, so none is closed unseen
    (none: of a selection)."""
    await service.get_case(db, actor, case_id)  # in the scope of the actor, before any lock
    await lock_cases(db, [case_id])  # the one lock order: app/cases/locks.py
    await lock_series(db, await alarms_in(db, [case_id]))
    case = await service.get_case(db, actor, case_id)
    await db.refresh(case)
    if action == "reopen":
        return await _reopen(db, actor, case, version, note)
    found = await charge.open_alarms(db, case.id)
    if not found:
        raise Invalid("case_closed", "The case has no open alarms.")
    any_ = found[0]
    if action == "take":
        await alarms.take(db, actor, any_.id)
    elif action == "assign" and user_id is not None:
        await alarms.assign(db, actor, any_.id, user_id, any_.version)
    elif action == "release":
        await alarms.release(db, actor, any_.id, any_.version)
    elif action == "state":
        await alarms.change_state(db, actor, any_.id, state or "", any_.version, note)
    elif action == "close":
        if version is not None and version != case.version:
            raise Conflict("version_conflict", "This case was changed meanwhile. Reload and try again.")
        if outcome == "duplicate":
            raise Invalid("invalid_outcome", "A case is no duplicate of an alarm.")
        for alarm_id in [a.id for a in found]:
            await alarms.act(db, actor, "close", alarm_id, outcome=outcome, note=note)
    else:
        raise Invalid("invalid_bulk_action", "Unknown action.")
    await db.refresh(case)
    return case


async def add_alarm(db: AsyncSession, actor: Actor, case_id: uuid.UUID, alarm_id: uuid.UUID, version: int, *,
                    reopen: bool = False, note: str = "") -> Case:
    """Put an open alarm into the case (`service.add_alarm`). A closed case takes none as it is: it would be open again with
    its decided alarms still closed. With `reopen` it is opened again first, with them, and `note` says why."""
    case = await service.get_case(db, actor, case_id)  # in the scope of the actor, before any lock
    await lock_cases(db, [case_id])  # the one lock order: app/cases/locks.py; all the alarms at once
    await lock_series(db, [alarm_id, *await alarms_in(db, [case_id])])
    await db.refresh(case)
    if case.state == "closed":
        if not reopen:
            raise Conflict("case_is_closed", "The case is closed: reopen it to add an alarm.")
        case = await _reopen(db, actor, case, version, note)
        version = case.version
    return await service.add_alarm(db, actor, case_id, alarm_id, version)


async def _reopen(db: AsyncSession, actor: Actor, case: Case, version: int | None, note: str) -> Case:
    """The closed case, open again with the alarms that were closed with its outcome. One closed as something else was
    decided apart, and one that repeats another follows it: they stay closed (the caller holds the locks)."""
    if case.state != "closed":
        raise Invalid("case_not_closed", "The case is not closed.")
    if version is not None and version != case.version:
        raise Conflict("version_conflict", "This case was changed meanwhile. Reload and try again.")
    found = list((await db.scalars(
        select(Alarm).where(Alarm.case_id == case.id, Alarm.state == "closed", Alarm.duplicate_of.is_(None),
                            Alarm.outcome.is_not_distinct_from(case.outcome))
        .order_by(Alarm.id).execution_options(populate_existing=True))).all())
    if not found:
        raise Invalid("case_only_repeats", "The alarms of this case repeat others: reopen them one by one.")
    for alarm in found:  # all before the first audit record, whose chain is the last lock
        await outbox.withdraw_closure(db, actor, alarm)
    for alarm_id, seen in [(a.id, a.version) for a in found]:
        await alarms.reopen(db, actor, alarm_id, note, seen)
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


__all__ = ["ACTIONS", "act", "add_alarm", "journal"]
