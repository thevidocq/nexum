"""Handling alarms: ownership, state, closure, journal.

Every change is one transaction: a guarded UPDATE (atomic condition or version), its journal entry and its
audit record. Two analysts acting at once never both succeed: the second gets a 409 with the reason.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import case, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.cases import charge, duplicates
from app.cases.duplicates import alarm_label
from app.cases.locks import alarms_in, cases_of, lock_cases, lock_series
from app.cases.membership import refresh
from app.core.errors import AppError, Conflict, Forbidden, Invalid
from app.core.logging import emit
from app.core.permissions import Perm, has, is_tenant_wide
from app.domain import alarm_states
from app.models import Alarm, Case, JournalEntry, Organization, User, UserOrganization
from app.services import audit
from app.services.alarm_queries import get_alarm
from app.services.context import Actor

USER_ENTRY_TYPES = ("note", "action", "organization_communication")
MAX_BODY = 20_000


def now() -> datetime:
    return datetime.now(UTC)


def _require(actor: Actor, perm: Perm) -> None:
    if not actor.can(perm):
        raise Forbidden(permission=perm.value)


def _entry(alarm: Alarm, actor: Actor, type_: str, body: str, details: dict | None = None,
           organization_visible: bool = False) -> JournalEntry:
    return JournalEntry(tenant_id=alarm.tenant_id, alarm_id=alarm.id, author_id=actor.user_id,
                        author_label=actor.name or actor.label or "system", type=type_, body=body, details=details,
                        organization_visible=organization_visible)


async def _record(db: AsyncSession, actor: Actor, action: str, alarm: Alarm, changes: dict[str, Any]) -> None:
    await audit.record(db, actor, action, tenant_id=alarm.tenant_id, target_type="alarm", target_id=alarm.id,
                       target_label=(alarm.external_ref or "") + " " + alarm.title[:200], changes=changes)


async def _guarded_update(db: AsyncSession, alarm: Alarm, version: int, values: dict, *extra) -> None:
    res = await db.execute(update(Alarm).where(Alarm.id == alarm.id, Alarm.version == version, *extra)
                           .values(**values, version=Alarm.version + 1, updated_at=now())
                           .execution_options(synchronize_session=False))
    if res.rowcount != 1:
        emit("alarm.version.conflict", alarm_id=alarm.id)
        raise Conflict("version_conflict", "This alarm was changed by someone else. Reload and try again.")
    await db.refresh(alarm)


def _must_own(actor: Actor, alarm: Alarm) -> None:
    if alarm.owner_id != actor.user_id and not actor.can(Perm.ALARM_ASSIGN_ANY):
        raise Forbidden("not_owner", "Only the owner (or a SOC lead) can do this. Take ownership first.")


def _not_an_occurrence(alarm: Alarm) -> None:
    """An open occurrence of a series is handled with its series: taken, moved and closed through the first alarm
    (closing that closes it). It can be separated first, to handle it on its own."""
    if alarm.duplicate_of is not None and alarm_states.is_open(alarm.state):
        raise Invalid("alarm_is_duplicate",
                      "The alarm is an occurrence of another one: it is handled with its series.")


async def _hold(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID) -> None:
    """Lock the alarm's case and its alarms (the lock order of app/cases/locks.py): what changes on one changes on all."""
    case_id = (await get_alarm(db, actor, alarm_id)).case_id
    if case_id is not None:
        await lock_cases(db, [case_id])
        await lock_series(db, await alarms_in(db, [case_id]))


async def _did(db: AsyncSession, actor: Actor, alarm: Alarm, type_: str, body: str, details: dict) -> None:
    """The journal entry of a change of owner or state, on the alarm and on those of its case, which follow it."""
    db.add(_entry(alarm, actor, type_, body, details))
    await charge.align_of(db, alarm, actor=actor, entry={"type": type_, "body": body, "details": details})


# --- Ownership -----------------------------------------------------------------
#
# In a case the owner and the state are the case's (app/cases/charge.py): taking, assigning, releasing or moving one of its
# alarms does it to the case.

async def take(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID) -> Alarm:
    _require(actor, Perm.ALARM_HANDLE)
    await _hold(db, actor, alarm_id)
    alarm = await get_alarm(db, actor, alarm_id)
    _not_an_occurrence(alarm)
    before_state = alarm.state
    res = await db.execute(
        update(Alarm).where(Alarm.id == alarm.id, Alarm.owner_id.is_(None), Alarm.state != "closed",
                            Alarm.duplicate_of.is_(None))
        .execution_options(synchronize_session=False)
        .values(owner_id=actor.user_id, version=Alarm.version + 1, updated_at=now(),
                state=case((Alarm.state == "new", "acknowledged"), else_=Alarm.state),
                acknowledged_at=func.coalesce(Alarm.acknowledged_at, now()), owner_active_at=now())
    )
    if res.rowcount != 1:
        await db.refresh(alarm)
        if alarm.state == "closed":
            raise Invalid("alarm_closed", "The alarm is closed.")
        _not_an_occurrence(alarm)  # became one meanwhile
        if alarm.owner_id == actor.user_id:
            return alarm  # already ours (double click, second tab): nothing to do, no conflict
        owner = await db.scalar(select(User.display_name).where(User.id == alarm.owner_id))
        emit("alarm.ownership.conflict", alarm_id=alarm.id)
        raise Conflict("ownership_conflict", "Another analyst took this alarm first.", owner=owner)
    await db.refresh(alarm)
    await _did(db, actor, alarm, "assignment", f"{actor.name or actor.label} took ownership",
               {"event": "taken", "user": actor.name or actor.label, "from_state": before_state, "to_state": alarm.state})
    await _record(db, actor, "alarm.ownership.taken", alarm, {"state": [before_state, alarm.state]})
    return alarm


async def separate(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID, version: int) -> Alarm:
    """*Not part of the series*: an occurrence becomes an alarm of its own (queue row, investigation, decisions)."""
    _require(actor, Perm.ALARM_HANDLE)
    await lock_cases(db, [(await get_alarm(db, actor, alarm_id)).case_id])
    alarm = await get_alarm(db, actor, alarm_id)
    if alarm.duplicate_of is None:
        raise Invalid("not_a_duplicate", "The alarm is not an occurrence of another one.")
    if alarm.state == "closed":
        raise Invalid("alarm_closed", "The alarm is closed.")
    original = alarm.duplicate_of
    state = alarm_states.state_after_separate(alarm.owner_id)
    # Nobody said that it is part of the case's attack: its series was.
    await _guarded_update(db, alarm, version, {"duplicate_of": None, "state": state,
                                               **({"case_status": "to_verify"} if alarm.case_id is not None else {})})
    db.add(_entry(alarm, actor, "state_change", f"{actor.name or actor.label} separated it from its series",
                  {"event": "separated", "user": actor.name or actor.label, "original": str(original)}))
    await _record(db, actor, "alarm.duplicate.separated", alarm,
                  {"duplicate_of": [str(original), None], "state": ["in_series", state]})
    await _update_case(db, actor, alarm, counted=False)
    return alarm


async def release(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID, version: int) -> Alarm:
    _require(actor, Perm.ALARM_HANDLE)
    await _hold(db, actor, alarm_id)
    alarm = await get_alarm(db, actor, alarm_id)
    if not alarm_states.is_open(alarm.state):
        raise Invalid("alarm_closed", "The alarm is closed.")  # who closed it stays its owner
    if alarm.owner_id is None:
        raise Invalid("not_assigned", "The alarm has no owner.")
    _must_own(actor, alarm)
    before = (alarm.state, alarm.owner_id)
    await _guarded_update(db, alarm, version, {"owner_id": None, "state": alarm_states.state_after_release(alarm.state)})
    await _did(db, actor, alarm, "assignment", f"{actor.name or actor.label} released ownership",
               {"event": "released", "user": actor.name or actor.label, "from_state": before[0], "to_state": alarm.state})
    await _record(db, actor, "alarm.ownership.released", alarm, {"owner_id": [before[1], None],
                                                                   "state": [before[0], alarm.state]})
    return alarm


async def release_alarms_of(db: AsyncSession, actor: Actor, user: User) -> int:
    """The user is about to be deleted: the open alarms they own go back to the queue, as when they release them (the
    database would only clear the owner, and leave them in charge of nobody)."""
    await lock_cases(db, (await db.scalars(select(Alarm.case_id).where(
        Alarm.owner_id == user.id, Alarm.tenant_id == user.tenant_id, Alarm.case_id.is_not(None)))).all())
    owned = (await db.scalars(select(Alarm).where(Alarm.owner_id == user.id, Alarm.tenant_id == user.tenant_id,
                                                  Alarm.state.in_(alarm_states.OPEN_STATES))
                              .order_by(Alarm.id).with_for_update())).all()  # all before the first audit record
    for alarm in owned:
        before = alarm.state
        await _guarded_update(db, alarm, alarm.version, {"owner_id": None, "owner_active_at": None,
                                                         "state": alarm_states.state_after_release(before)})
        db.add(_entry(alarm, actor, "assignment", f"Released to the queue: the account of {user.display_name} was deleted",
                      {"event": "released", "user": user.display_name, "from_state": before, "to_state": alarm.state}))
        await _record(db, actor, "alarm.ownership.released", alarm, {
            "owner_id": [user.id, None], "state": [before, alarm.state], "reason": "user_deleted"})
    for alarm in {a.case_id: a for a in owned if a.case_id is not None}.values():
        await charge.align_of(db, alarm, actor=actor)
    return len(owned)


async def assign(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID, user_id: uuid.UUID, version: int) -> Alarm:
    _require(actor, Perm.ALARM_ASSIGN_ANY)
    await _hold(db, actor, alarm_id)
    alarm = await get_alarm(db, actor, alarm_id)
    if alarm.state == "closed":
        raise Invalid("alarm_closed", "The alarm is closed.")
    _not_an_occurrence(alarm)
    target = await db.scalar(select(User).where(User.id == user_id, User.tenant_id == alarm.tenant_id,
                                                 User.status == "active"))
    if target is None or not has(target.role, Perm.ALARM_HANDLE):
        raise Invalid("invalid_assignee", "This user cannot handle alarms.")
    if not (target.all_organizations or is_tenant_wide(target.role)):
        in_scope = await db.scalar(select(UserOrganization.user_id).where(
            UserOrganization.user_id == target.id, UserOrganization.organization_id == alarm.organization_id))
        if in_scope is None:
            raise Invalid("assignee_out_of_scope", "This user is not assigned to the alarm's organization.")
    before = (alarm.state, alarm.owner_id)
    await _guarded_update(db, alarm, version, {
        "owner_id": target.id, "state": alarm_states.state_after_take(alarm.state),
        "acknowledged_at": alarm.acknowledged_at or now(), "owner_active_at": now()})
    await _did(db, actor, alarm, "assignment", f"{actor.name or actor.label} assigned to {target.display_name}",
               {"event": "assigned", "user": actor.name or actor.label, "assignee": target.display_name,
                "from_state": before[0], "to_state": alarm.state})
    await _record(db, actor, "alarm.ownership.assigned", alarm, {"owner_id": [before[1], target.id],
                                                                   "assignee": target.display_name,
                                                                   "state": [before[0], alarm.state]})
    return alarm


# --- State ---------------------------------------------------------------------

async def change_state(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID, target: str, version: int,
                       note: str | None) -> Alarm:
    _require(actor, Perm.ALARM_HANDLE)
    await _hold(db, actor, alarm_id)
    alarm = await get_alarm(db, actor, alarm_id)
    _must_own(actor, alarm)
    _not_an_occurrence(alarm)
    if not alarm_states.can_transition(alarm.state, target):
        raise Invalid("invalid_transition", f"An alarm cannot move from {alarm.state} to {target}.",
                      current=alarm.state, target=target)
    before = alarm.state
    await _guarded_update(db, alarm, version, {"state": target, "owner_active_at": now()})
    await _did(db, actor, alarm, "state_change", note or f"{before} -> {target}",
               {"event": "state_changed", "from": before, "to": target, "note": bool(note)})
    await _record(db, actor, "alarm.state.changed", alarm, {"state": [before, target]})
    return alarm


async def close(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID, outcome: str, note: str, version: int,
                duplicate_of: uuid.UUID | None) -> Alarm:
    _require(actor, Perm.ALARM_CLOSE)
    # Its case first (the lock order of app/cases/locks.py): closing its last open alarm closes it.
    case_id = (await get_alarm(db, actor, alarm_id)).case_id
    await lock_cases(db, [case_id])
    await lock_series(db, [alarm_id])  # with its occurrences, closed with it
    # Locked: an import marking a new occurrence of this alarm waits, so close_for sees it (or the import sees the
    # alarm closed and starts a new series), and no occurrence attaches while it is closed as a duplicate.
    alarm = await get_alarm(db, actor, alarm_id, for_update=True)
    if not alarm_states.is_open(alarm.state):
        raise Invalid("alarm_closed", "The alarm is closed.")
    _not_an_occurrence(alarm)
    if alarm.owner_id not in (None, actor.user_id) and not actor.can(Perm.ALARM_ASSIGN_ANY):
        raise Forbidden("not_owner", "Only the owner (or a SOC lead) can do this. Take ownership first.")
    if outcome not in alarm_states.OUTCOMES:
        raise Invalid("invalid_outcome", "Unknown outcome.")
    if not note.strip():
        raise Invalid("note_required", "A closing note is required.")
    if outcome == "duplicate":
        if duplicate_of is None or duplicate_of == alarm.id:
            raise Invalid("duplicate_of_required", "Choose the alarm this one duplicates.")
        original = await get_alarm(db, actor, duplicate_of)
        # A series is one organization's, one level deep: never another customer's alarm, never an occurrence
        # (which would also allow cycles), never an alarm that is itself the original of a series.
        if original.organization_id != alarm.organization_id:
            raise Invalid("duplicate_other_organization", "The alarm this one duplicates belongs to another "
                          "organization.")
        if original.duplicate_of is not None:
            raise Invalid("duplicate_of_occurrence", "That alarm repeats another: choose the series' original.")
        if await db.scalar(select(Alarm.id).where(Alarm.duplicate_of == alarm.id).limit(1)):
            raise Invalid("alarm_has_occurrences", "Other alarms repeat this one: it cannot be closed as a duplicate.")
    elif duplicate_of is not None:
        raise Invalid("duplicate_of_not_allowed", "Only a duplicate refers to another alarm.")
    before = (alarm.state, alarm.owner_id)
    await _guarded_update(db, alarm, version, {
        "state": "closed", "outcome": outcome, "closed_at": now(), "duplicate_of": duplicate_of,
        "owner_id": alarm.owner_id or actor.user_id})
    db.add(_entry(alarm, actor, "state_change", note.strip(),
                  {"event": "closed", "from": before[0], "outcome": outcome,
                   "duplicate_of": str(duplicate_of) if duplicate_of else None}))
    await _record(db, actor, "alarm.closed", alarm, {"state": [before[0], "closed"], "outcome": [None, outcome]})
    # Its occurrences follow it: closed as its duplicates (the source is updated only by an approved verdict).
    await duplicates.close_for(db, alarm, actor.name or actor.label, with_case=False, send=False,
                               why=f"{alarm_label(alarm)} was closed")
    await _update_case(db, actor, alarm, counted=outcome != "duplicate")
    return alarm


async def _update_case(db: AsyncSession, actor: Actor, alarm: Alarm, *, counted: bool = True) -> None:
    """The alarm's case after its change (the case is locked): its state; and, when the alarm became or was a
    duplicate (`counted` False: duplicates are not counted among a case's alarms), its number, severity and name."""
    case = await db.get(Case, alarm.case_id) if alarm.case_id is not None else None
    if case is None:
        return
    if not counted:
        from app.cases import service as cases  # builds on this module
        if await cases.shrunk(db, actor, case):
            return
    await charge.align(db, case, actor=actor)
    if not counted:
        await refresh(db, case)


async def reopen(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID, note: str, version: int) -> Alarm:
    _require(actor, Perm.ALARM_REOPEN)
    # Its case first (the lock order of app/cases/locks.py): it is open again.
    await lock_cases(db, [(await get_alarm(db, actor, alarm_id)).case_id])
    alarm = await get_alarm(db, actor, alarm_id, for_update=True)
    if alarm.state != "closed":
        raise Invalid("alarm_not_closed", "The alarm is not closed.")
    if not note.strip():
        raise Invalid("note_required", "Explain why the alarm is reopened.")
    outcome = alarm.outcome
    state = alarm_states.state_after_reopen(alarm.owner_id)
    # In charge again from now: not stalled for the time it was closed.
    owned = {"acknowledged_at": alarm.acknowledged_at or now(), "owner_active_at": now()} if alarm.owner_id else {}
    await _guarded_update(db, alarm, version, {"state": state, "outcome": None, "closed_at": None,
                                               "duplicate_of": None, **owned})
    db.add(_entry(alarm, actor, "state_change", note.strip(), {"event": "reopened", "previous_outcome": outcome}))
    from app.sync import outbox  # builds on the alarms
    await outbox.withdraw_closure(db, actor, alarm)  # before the audit record, whose chain is the last lock
    await _record(db, actor, "alarm.reopened", alarm, {"state": ["closed", state], "outcome": [outcome, None]})
    await _update_case(db, actor, alarm, counted=outcome != "duplicate")
    return alarm


# --- Journal -------------------------------------------------------------------

async def journal(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID) -> list[JournalEntry]:
    alarm = await get_alarm(db, actor, alarm_id)
    q = select(JournalEntry).where(JournalEntry.alarm_id == alarm.id)
    if not actor.can(Perm.ALARM_HANDLE):  # viewers see what is meant for the organization
        q = q.where(JournalEntry.organization_visible.is_(True))
    return list((await db.scalars(q.order_by(JournalEntry.created_at.desc(), JournalEntry.seq.desc()))).all())


async def add_entry(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID, type_: str, body: str,
                    organization_visible: bool) -> JournalEntry:
    _require(actor, Perm.ALARM_HANDLE)
    await _hold(db, actor, alarm_id)
    alarm = await get_alarm(db, actor, alarm_id)
    if type_ not in USER_ENTRY_TYPES:
        raise Invalid("invalid_entry_type", "Unknown journal entry type.")
    body = body.strip()
    if not body or len(body) > MAX_BODY:
        raise Invalid("invalid_entry_body", "The entry must contain 1 to 20000 characters.")
    entry = _entry(alarm, actor, type_, body, None, organization_visible)
    db.add(entry)
    await db.flush()
    await audit.record(db, actor, "journal.entry.added", tenant_id=alarm.tenant_id, target_type="alarm",
                       target_id=alarm.id, target_label=(alarm.external_ref or "") + " " + alarm.title[:200],
                       changes={"entry_id": str(entry.id), "type": type_, "organization_visible": organization_visible})
    if alarm.owner_id == actor.user_id:  # the owner acting on its own alarm resets the stalled clock
        same = (Alarm.case_id == alarm.case_id) & (Alarm.owner_id == actor.user_id) if alarm.case_id else Alarm.id == alarm.id
        await db.execute(update(Alarm).where(same).values(owner_active_at=now())
                         .execution_options(synchronize_session=False))
    await db.refresh(entry)
    return entry


async def org_handlers(db: AsyncSession, actor: Actor, organization_id: uuid.UUID) -> list[User]:
    """Active users who can handle alarms of one organization (for bulk assign). Scope is checked: the caller must
    see the organization."""
    org = await db.scalar(select(Organization).where(Organization.id == organization_id,
                                                     Organization.tenant_id == actor.tenant_id))
    scope = actor.organization_scope()
    if org is None or (scope is not None and organization_id not in scope):
        raise Invalid("invalid_organization", "Organization not found.")
    users = (await db.scalars(select(User).where(User.tenant_id == actor.tenant_id, User.status == "active")
                              .order_by(func.lower(User.display_name)))).all()
    scoped_ids = set((await db.scalars(select(UserOrganization.user_id)
                                       .where(UserOrganization.organization_id == organization_id))).all())
    return [u for u in users if has(u.role, Perm.ALARM_HANDLE)
            and (u.all_organizations or is_tenant_wide(u.role) or u.id in scoped_ids)]


async def assignable_users(db: AsyncSession, actor: Actor, alarm_id: uuid.UUID) -> list[User]:
    """Active users who can handle this alarm: the permission, and the alarm's organization in their scope."""
    alarm = await get_alarm(db, actor, alarm_id)
    users = (await db.scalars(select(User).where(User.tenant_id == alarm.tenant_id, User.status == "active")
                              .order_by(func.lower(User.display_name)))).all()
    scoped_ids = set((await db.scalars(select(UserOrganization.user_id)
                                       .where(UserOrganization.organization_id == alarm.organization_id))).all())
    return [u for u in users if has(u.role, Perm.ALARM_HANDLE)
            and (u.all_organizations or is_tenant_wide(u.role) or u.id in scoped_ids)]


MAX_BULK = 100


async def act(db: AsyncSession, actor: Actor, action: str, alarm_id: uuid.UUID, *, user_id: uuid.UUID | None = None,
              outcome: str | None = None, note: str | None = None) -> None:
    """One alarm of a selection: assign it (to oneself: who may not assign to others takes it) or close it."""
    if action == "assign" and user_id == actor.user_id and not actor.can(Perm.ALARM_ASSIGN_ANY):
        await take(db, actor, alarm_id)
    elif action == "assign":
        await assign(db, actor, alarm_id, user_id, (await get_alarm(db, actor, alarm_id)).version)
    elif action == "close":
        await close(db, actor, alarm_id, outcome, note, (await get_alarm(db, actor, alarm_id)).version, None)
    else:
        raise Invalid("invalid_bulk_action", "Unknown bulk action.")


async def bulk_act(db: AsyncSession, actor: Actor, action: str, alarm_ids: list[uuid.UUID], *,
                   user_id: uuid.UUID | None = None, outcome: str | None = None, note: str | None = None,
                   ) -> tuple[int, dict[str, str]]:
    """Assign or close many alarms at once (queue selection). Each alarm is its own savepoint: one that cannot be
    acted on (closed, out of scope, a conflict) is skipped with its error code, the rest go ahead. The caller
    commits. Returns (how many done, {alarm id: error code} for the skipped)."""
    done = 0
    skipped: dict[str, str] = {}
    # All of them first, in the one lock order (app/cases/locks.py): two selections with alarms in common wait on each
    # other, whatever their order, never a deadlock.
    await lock_cases(db, await cases_of(db, alarm_ids))
    await lock_series(db, alarm_ids)
    for alarm_id in dict.fromkeys(alarm_ids):  # de-duplicated, order kept
        try:
            async with db.begin_nested():  # a failure rolls back only this alarm, never the whole batch
                await act(db, actor, action, alarm_id, user_id=user_id, outcome=outcome, note=note)
            done += 1
        except AppError as exc:
            skipped[str(alarm_id)] = exc.code
    return done, skipped
