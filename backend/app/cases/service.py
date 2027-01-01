"""Cases for analysts: list, read, create, take an alarm out of its case (it never rejoins it automatically), add one
(confirmed), merge two cases of one organization, dismiss a merge proposal. Every change is a conditional update on
the case's `version`, with its audit record and journal entries, in one transaction. A case has its own
owner and state (app.cases.charge) and its own verdict (the runs with its `case_id`)."""

import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Text, delete, func, literal, or_, select, true, update
from sqlalchemy import case as case_expression
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import standing
from app.cases import charge
from app.cases.locks import alarms_in, lock_alarms, lock_series
from app.cases.membership import (
    alarm_label,
    case_label,
    followed,
    join,
    new_case,
    not_given,
    refresh,
    set_main,
    tactics,
    take_out,
)
from app.cases.timing import event_at
from app.core.errors import Conflict, Forbidden, Invalid, NotFound
from app.core.permissions import Perm
from app.domain.alarm_states import OPEN_STATES
from app.domain.severity import SEVERITIES, rank
from app.models import AiRun, Alarm, AlarmEntity, Case, CaseExclusion, CaseMergeProposal, JournalEntry, Organization, User
from app.services import alarms, audit, list_order
from app.services.alarm_queries import latest_run, like_pattern, matching
from app.services.context import Actor
from app.services.list_order import Key
from app.services.timespan import position

PAGE_LISTED = 500  # cases in one answer of the list, unless it asks for more
MAX_LISTED = 10_000
MIN_ALARMS = 2  # a case not decided yet that is left with one alarm is dissolved
VIEWS = ("to_verify", "awaiting", "needs_analyst", "failed", "running", "open", "mine", "all")
TREND_HOURS = 24
CASE_NUMBER = re.compile(r"(?:case-?|#)?\s*(\d{1,18})", re.IGNORECASE | re.ASCII)


def _scoped(actor: Actor, q):
    q = q.where(Case.tenant_id == actor.tenant_id)
    scope = actor.organization_scope()
    return q if scope is None else q.where(Case.organization_id.in_(scope))


MEMBER_COLUMNS = ("id", "case_id", "duplicate_of", "case_status", "mitre_tactics", "first_event_at",
                  "last_event_at", "created_at")


def view(case: Case, organization: str | None, alarms: list[Any]) -> dict[str, Any]:
    """The case with what its alarms (their MEMBER_COLUMNS) say: tactics in time order, the event window, the duplicates
    count."""
    chain = [a for a in alarms if a.duplicate_of is None]
    times = [t for a in chain for t in (a.first_event_at or a.created_at, a.last_event_at or a.first_event_at
                                         or a.created_at)]
    return {"id": str(case.id), "number": case.number, "ref": case_label(case), "title": case.title,
            "name": case.name, "subjects": case.subjects or [], "reason": case.reason, "severity": case.severity,
            "status": case.status,
            "to_verify": sum(a.case_status == "to_verify" for a in chain),  # those its verdict has to decide
            "alarm_count": len(chain), "duplicate_count": len(alarms) - len(chain),
            "tactics": tactics(chain), "first_event_at": min(times) if times else None,
            "last_event_at": max(times) if times else None,
            "state": case.state, "outcome": case.outcome,
            "main_alarm_id": str(case.main_alarm_id) if case.main_alarm_id else None,
            "organization_id": str(case.organization_id), "organization": organization, "version": case.version,
            "created_at": case.created_at, "updated_at": case.updated_at}


def _order(sort: str) -> list[Key]:
    """The keys of the list's order: the column, then the newest first."""
    column, desc = list_order.parse(sort, list_order.CASE_COLUMNS)
    if column == "severity":
        keys = [Key(case_expression({s: rank(s) for s in SEVERITIES}, value=Case.severity, else_=0), desc)]
    elif column == "id":
        keys = [Key(Case.number, desc)]
    elif column == "title":  # the name given, else the one built from the subjects
        first = func.coalesce(Case.name, Case.subjects[0].astext)
        second = case_expression((Case.name.is_(None), Case.subjects[1].astext))
        keys = [*list_order.values(list_order.text(first), desc), Key(list_order.text(func.coalesce(second, "")), desc)]
    elif column == "composition":
        to_verify = (select(func.count(Alarm.id)).where(Alarm.case_id == Case.id, Alarm.case_status == "to_verify",
                                                        Alarm.duplicate_of.is_(None))
                     .correlate(Case).scalar_subquery())
        keys = [Key(to_verify, desc)]
    elif column == "verdict":
        keys = list_order.verdict(Case, desc)
    elif column == "state":
        keys = list_order.state(Case, desc)
    elif column == "owner":
        keys = list_order.values(list_order.text(User.display_name), desc)
    else:
        keys = [Key(Case.created_at, not desc)]
    return [*keys, Key(Case.created_at, True), Key(Case.id, True)]


def _filtered(query, actor: Actor, *, severity: list[str] | None = None, organization_id: list[uuid.UUID] | None = None,
              connector_id: uuid.UUID | None = None, q: str | None = None, since=None, until=None):
    """The list's filters. `connector_id`: the cases with an alarm of this source. The query joins the organization."""
    if severity:
        query = query.where(Case.severity.in_(severity))
    if organization_id:
        query = query.where(Case.organization_id.in_(organization_id))
    if connector_id:
        query = query.where(select(Alarm.id).where(Alarm.case_id == Case.id, Alarm.connector_id == connector_id).exists())
    if q:
        term = q.strip()
        like = like_pattern(term)
        # Its name, its organization, or one of its alarms, by reference or by entity.
        conds = [Case.title.ilike(like, escape="\\"), func.cast(Case.subjects, Text).ilike(like, escape="\\"),
                 Organization.name.ilike(like, escape="\\"),
                 Case.id.in_(select(Alarm.case_id).where(
                     Alarm.case_id.is_not(None), Alarm.id.in_(matching(actor, term, titles=False))))]
        if number := CASE_NUMBER.fullmatch(term):  # "CASE-14", "14"; not the digits of a host, an address or a hash
            conds.append(Case.number == int(number[1]))
        query = query.where(or_(*conds))
    # When the case happened: its event window (else its creation). Same basis as the alarm queue's time range.
    when = func.coalesce(Case.last_event_at, Case.first_event_at, Case.created_at)
    if since is not None:
        query = query.where(when >= since)
    if until is not None:
        query = query.where(when < until)
    return query


def _to_verify():
    """An alarm of the case that its verdict has to decide."""
    return select(Alarm.id).where(Alarm.case_id == Case.id, Alarm.case_status == "to_verify",
                                  Alarm.duplicate_of.is_(None)).exists()


def _view_conditions(view: str, actor: Actor, status: Any, review_state: Any) -> list[Any]:
    """The cases of a view: by its investigation (seen by who sees the verdicts), state and owner. `status`,
    `review_state`: those of the investigation that stands."""
    if view == "all":
        return []
    open_ = Case.state != "closed"
    if view == "open":
        return [open_]
    if view == "to_verify":
        return [open_, or_(Case.status == "to_verify", _to_verify())]
    if view == "mine":
        return [open_, Case.owner_id == actor.user_id]
    if not actor.can(Perm.AI_USE):
        return [literal(False)]
    if view == "running":
        return [open_, status.in_(("queued", "running"))]
    if view == "failed":
        return [open_, status == "failed"]
    return [open_, status == "succeeded", review_state == view]


def _listed(actor: Actor, view: str, *columns: Any, **filters: Any):
    """The cases of a view with the list's filters: what the list shows and what its counts count."""
    query = _scoped(actor, select(*columns).join(Organization, Organization.id == Case.organization_id))
    return _filtered(query.where(*_view_conditions(
        view, actor, latest_run(AiRun.status, Case), latest_run(AiRun.review_state, Case))), actor, **filters)


async def list_cases(db: AsyncSession, actor: Actor, *, view: str = "open", sort: str = list_order.DEFAULT,
                     limit: int = PAGE_LISTED, ids: list[uuid.UUID] | None = None,
                     **filters: Any) -> list[tuple[Case, str, list[Any]]]:
    """The first `limit` cases of a view with their alarms (`_filtered`), sorted by any column, as the alarm queue. `ids`:
    only among these."""
    query = _listed(actor, view, Case, Organization.name, **filters).outerjoin(User, User.id == Case.owner_id)
    if ids is not None:
        query = query.where(Case.id.in_(ids))
    rows = (await db.execute(query.order_by(*list_order.ordering(_order(sort))).limit(limit))).all()
    members: dict[uuid.UUID, list[Alarm]] = {c.id: [] for c, _ in rows}
    if rows:
        # Only what `view` reads of them: a case holds hundreds of alarms with its series.
        for a in (await db.execute(select(*(getattr(Alarm, c) for c in MEMBER_COLUMNS))
                                   .where(Alarm.case_id.in_(list(members))).order_by(Alarm.created_at))).all():
            members[a.case_id].append(a)
    return [(c, name, members[c.id]) for c, name in rows]


async def get_case(db: AsyncSession, actor: Actor, case_id: uuid.UUID, *, for_update: bool = False) -> Case:
    q = _scoped(actor, select(Case).where(Case.id == case_id))
    case = await db.scalar(q.with_for_update(key_share=True) if for_update else q)
    if case is None:
        raise NotFound("case_not_found", "Case not found.")
    return case


async def cases_of_alarms(db: AsyncSession, alarm_ids: list[uuid.UUID]) -> dict[uuid.UUID, uuid.UUID]:
    """The case of each of these alarms that is in one."""
    return dict((await db.execute(select(Alarm.id, Alarm.case_id).where(
        Alarm.id.in_(alarm_ids), Alarm.case_id.is_not(None)))).tuples().all())


async def case_alarms(db: AsyncSession, case_id: uuid.UUID) -> list[Alarm]:
    return list((await db.scalars(select(Alarm).where(Alarm.case_id == case_id).order_by(Alarm.created_at))).all())


async def _bump(db: AsyncSession, case: Case, version: int) -> None:
    res = await db.execute(update(Case).where(Case.id == case.id, Case.version == version)
                           .values(version=Case.version + 1))
    if res.rowcount != 1:
        raise Conflict("version_conflict", "This case was changed meanwhile. Reload and try again.")
    await db.refresh(case)


async def _manual(db: AsyncSession, case: Case) -> None:
    """An analyst changed the case. Written at once: `refresh` reads the case again, and would drop a pending change."""
    await db.execute(update(Case).where(Case.id == case.id).values(reason="manual"))


def _entry(alarm: Alarm, actor: Actor, body: str, details: dict) -> JournalEntry:
    return JournalEntry(tenant_id=alarm.tenant_id, alarm_id=alarm.id, author_id=actor.user_id,
                        author_label=actor.name or actor.label or "", type="enrichment", body=body, details=details)


async def detach(db: AsyncSession, actor: Actor, case_id: uuid.UUID, alarm_id: uuid.UUID, version: int) -> Case | None:
    """Take an alarm out of its case. A case not decided yet is dissolved when one alarm is left; a decided one, the
    record of the decision, only when none is (returns None)."""
    case = await get_case(db, actor, case_id, for_update=True)
    await _bump(db, case, version)
    alarm = await db.scalar(select(Alarm).where(Alarm.id == alarm_id, Alarm.case_id == case.id))
    if alarm is None:
        raise NotFound("alarm_not_in_case", "This alarm is not in the case.")
    if alarm.duplicate_of is not None:
        raise Invalid("alarm_is_duplicate", "The alarm is an occurrence of another one: it leaves with that one.")
    await lock_series(db, await alarms_in(db, [case.id]))  # a case left with one alarm frees that one too
    lost = await take_out(db, case, alarm, by=actor.name or actor.label or "", actor=actor)
    rest = await case_alarms(db, case.id)
    if _too_small(case, rest):
        await dissolve(db, actor, case, rest)
        return None
    await _manual(db, case)
    await charge.align(db, case, actor=actor)
    await refresh(db, case)
    if lost:  # as when two cases are merged: a new verdict, where the investigations start on their own
        from app.cases import case_runs, left_out
        if run_id := await case_runs.request_verdict(db, case):
            db.info.setdefault(left_out.STARTED, []).append(run_id)
    return case


def _too_small(case: Case, alarms_: list[Alarm]) -> bool:
    return sum(a.duplicate_of is None for a in alarms_) < (1 if case.status == "confirmed" else MIN_ALARMS)


async def shrunk(db: AsyncSession, actor: Actor, case: Case) -> bool:
    """One of its alarms became the repetition of another: a case nobody decided is dissolved when fewer than two are left,
    as when they are taken out. One with no alarm open is over instead, and closes. True when it was dissolved (the case and
    its alarms are locked)."""
    rest = await case_alarms(db, case.id)
    if case.status == "confirmed" or not _too_small(case, rest) or not any(a.state in OPEN_STATES for a in rest):
        return False
    await dissolve(db, actor, case, rest)
    return True


async def dissolve(db: AsyncSession, actor: Actor, case: Case, rest: list[Alarm]) -> None:
    if case.continues_case_id:  # what is left of it still follows that case
        await db.execute(update(Alarm).where(Alarm.case_id == case.id, Alarm.duplicate_of.is_(None))
                         .values(follows_case_id=case.continues_case_id))
        await db.execute(update(Case).where(Case.continues_case_id == case.id).values(continues_case_id=case.continues_case_id))
    await db.execute(update(Alarm).where(Alarm.case_id == case.id).values(case_id=None, case_role=None,
                                                                          case_status=None))
    await standing.give_back(db, case.id)
    await standing.release(db, [a.id for a in rest])
    for a in rest:
        db.add(_entry(a, actor, f"Case {case_label(case)} dissolved.", {"event": "case_left", "case": case_label(case)}))
    await audit.record(db, actor, "case.dissolved", tenant_id=case.tenant_id, target_type="case", target_id=case.id,
                       target_label=case_label(case), changes={"alarms": [str(a.id) for a in rest]})
    await db.delete(case)


async def merge(db: AsyncSession, actor: Actor, case_id: uuid.UUID, other_id: uuid.UUID, version: int,
                other_version: int) -> Case:
    """Move the other case's alarms into this one (same organization); the other case is removed."""
    if case_id == other_id:
        raise Invalid("same_case", "Choose another case.")
    # Locked in id order: two analysts merging the same pair from opposite sides never deadlock.
    first, second = sorted((case_id, other_id), key=str)
    locked = {first: await get_case(db, actor, first, for_update=True),
              second: await get_case(db, actor, second, for_update=True)}
    case, other = locked[case_id], locked[other_id]
    if other.organization_id != case.organization_id:
        raise Invalid("case_other_organization", "Only cases of the same organization can be merged.")
    await _bump(db, case, version)
    await _bump(db, other, other_version)
    mine, moved = await alarms_in(db, [case.id]), await case_alarms(db, other.id)
    await db.execute(update(Alarm).where(Alarm.case_id == other.id).values(case_id=case.id))
    for a in moved:
        db.add(_entry(a, actor, f"Moved to case {case_label(case)} (merged with {case_label(other)}).",
                      {"event": "case_joined", "case": case_label(case), "case_id": str(case.id), "reason": "manual"}))
    await audit.record(db, actor, "case.merged", tenant_id=case.tenant_id, target_type="case", target_id=case.id,
                       target_label=case_label(case), changes={"merged": case_label(other), "alarms": len(moved)})
    await db.execute(update(CaseMergeProposal).where(
        CaseMergeProposal.status == "open",
        or_((CaseMergeProposal.case_id == case.id) & (CaseMergeProposal.other_case_id == other.id),
            (CaseMergeProposal.case_id == other.id) & (CaseMergeProposal.other_case_id == case.id)))
        .values(status="merged", decided_label=actor.name or actor.label, updated_at=func.now()))
    await _carry_over(db, actor, case, other)
    # What followed the merged case, or continued it, follows this one; and this one what that continued, if nothing itself.
    await db.execute(update(Alarm).where(Alarm.follows_case_id == other.id).values(follows_case_id=case.id))
    before = await _continued(db, case)  # one this case comes after cannot come after it
    await db.execute(update(Case).where(Case.continues_case_id == other.id, Case.id != case.id).values(
        continues_case_id=case_expression((Case.id.in_(before), None), else_=case.id)))
    if case.continues_case_id in (None, other.id):
        goes_on = other.continues_case_id if other.continues_case_id != case.id else None
        await db.execute(update(Case).where(Case.id == case.id).values(continues_case_id=goes_on))
    # The verdict of the merged case is not this one's: only a case with no investigation of its own takes it. The others
    # are decided with this case.
    led = other.main_alarm_id
    taken = not await db.scalar(select(AiRun.id).where(AiRun.case_id == case.id).limit(1)) and await db.scalar(
        select(AiRun.id).where(AiRun.case_id == other.id).limit(1)) is not None
    if not taken:
        await standing.give_back(db, other.id)
    else:
        await db.execute(update(AiRun).where(AiRun.case_id == other.id).values(case_id=case.id))
        await set_main(db, case, await db.get(Alarm, led) if led else None)
    await standing.hold(db, [a.id for a in moved])
    await db.delete(other)
    await charge.align(db, case, actor=actor)
    await _manual(db, case)
    await refresh(db, case)
    await db.flush()
    # The verdict there is knows nothing of the alarms that came (nor, when it came with them, of those that were here): a new
    # one, where the investigations start on their own; elsewhere they are to verify, and the analyst asks for it.
    from app.cases import case_runs, left_out
    if run_id := await case_runs.request_verdict(db, case):
        db.info.setdefault(left_out.STARTED, []).append(run_id)
    else:
        await not_given(db, case, mine if taken else [a.id for a in moved])
    return case


async def _continued(db: AsyncSession, case: Case) -> set[uuid.UUID]:
    """The cases this one goes on from, one after the other."""
    found: set[uuid.UUID] = set()
    at = case.continues_case_id
    while at is not None and at not in found:
        found.add(at)
        at = await db.scalar(select(Case.continues_case_id).where(Case.id == at))
    return found


async def _carry_over(db: AsyncSession, actor: Actor, case: Case, other: Case) -> None:
    """What the merged case held beyond its alarms passes to the case it is merged into: its exclusions (an alarm
    taken out never rejoins the merged alarms automatically) and its open merge proposals with third cases (one
    open proposal per pair: a proposal the case already has with that case makes the other one merged)."""
    await db.execute(pg_insert(CaseExclusion).from_select(
        ["id", "tenant_id", "case_id", "alarm_id", "by_label", "created_at"],
        select(func.gen_random_uuid(), CaseExclusion.tenant_id, literal(case.id), CaseExclusion.alarm_id,
               CaseExclusion.by_label, CaseExclusion.created_at).where(CaseExclusion.case_id == other.id))
        .on_conflict_do_nothing(index_elements=["case_id", "alarm_id"]))
    proposals = list(await db.scalars(select(CaseMergeProposal).where(
        CaseMergeProposal.status == "open",
        or_(CaseMergeProposal.case_id == other.id, CaseMergeProposal.other_case_id == other.id))))
    for p in proposals:
        third = p.other_case_id if p.case_id == other.id else p.case_id
        existing = await db.scalar(select(CaseMergeProposal.id).where(
            CaseMergeProposal.status == "open", CaseMergeProposal.id != p.id,
            or_((CaseMergeProposal.case_id == case.id) & (CaseMergeProposal.other_case_id == third),
                (CaseMergeProposal.case_id == third) & (CaseMergeProposal.other_case_id == case.id))))
        if existing is not None or third == case.id:
            p.status, p.decided_label = "merged", actor.name or actor.label
        elif p.case_id == other.id:
            p.case_id = case.id
        else:
            p.other_case_id = case.id
    await db.flush()

async def create(db: AsyncSession, actor: Actor, alarm_ids: list[uuid.UUID], *, name: str = "",
                 owner_id: uuid.UUID | None = None, note: str = "") -> Case:
    """A case an analyst builds: at least two open alarms of one organization, in no case, confirmed (their choice). It
    is to verify until its verdict is approved, as every case. `owner_id`: who is in charge of it, so of its alarms; without
    the permission to assign, one that a colleague has is refused."""
    wanted = set(alarm_ids)
    if len(wanted) < MIN_ALARMS:
        raise Invalid("case_too_small", "A case needs at least two alarms.")
    scope = actor.organization_scope()
    found = await lock_alarms(db, wanted)
    chosen = [a for a in found.values() if a.tenant_id == actor.tenant_id and (scope is None or a.organization_id in scope)]
    if len(chosen) != len(wanted):
        raise NotFound("alarm_not_found", "Alarm not found.")
    if len({a.organization_id for a in chosen}) > 1:
        raise Invalid("case_alarms_organizations", "The alarms of a case are of one organization.")
    for alarm in chosen:
        ref = alarm_label(alarm)  # which of the selection it is
        if alarm.case_id is not None:
            raise Conflict("case_alarm_taken", f"The alarm {ref} is already in a case.", ref=ref)
        if alarm.duplicate_of is not None:
            raise Invalid("case_alarm_duplicate", f"The alarm {ref} follows the one it repeats: add that one.", ref=ref)
        if alarm.state not in OPEN_STATES:
            raise Invalid("case_alarm_closed", f"The alarm {ref} is closed.", ref=ref)
    # It begins with the most severe, the earliest of them: its investigation finds which one it is about.
    chosen.sort(key=lambda a: (-rank(a.severity), event_at(a), str(a.id)))
    if owner_id is not None:
        for alarm in chosen:
            if alarm.owner_id == owner_id:
                continue
            if actor.can(Perm.ALARM_ASSIGN_ANY):
                await alarms.assign(db, actor, alarm.id, owner_id, alarm.version)
            elif owner_id != actor.user_id:
                raise Forbidden("forbidden", "You cannot assign alarms to others.")
            else:  # a colleague's is refused, as when it is taken
                await alarms.take(db, actor, alarm.id)
    elif len({a.owner_id for a in chosen if a.owner_id}) > 1 and not actor.can(Perm.ALARM_ASSIGN_ANY):
        raise Conflict("ownership_conflict", "The alarms have different owners: a case has one.")
    case = await new_case(db, chosen[0], reason="manual", name=name.strip() or None, actor=actor,
                          continues=await followed(db, chosen))
    for alarm in chosen:
        if not await join(db, case, alarm, status="confirmed", reason="manual", by=actor.name or actor.label or "",
                          actor=actor):
            raise Conflict("case_alarm_taken", "The alarm is already in a case.", ref=alarm_label(alarm))
    await refresh(db, case)
    if note.strip():
        await alarms.add_entry(db, actor, chosen[0].id, "note", note, False)
    return case


async def add_alarm(db: AsyncSession, actor: Actor, case_id: uuid.UUID, alarm_id: uuid.UUID, version: int) -> Case:
    """Put an open alarm of the same organization, not in another case, into the case, confirmed (the analyst's choice:
    an exclusion from this case is lifted), or to verify where the case has a verdict that says nothing of it."""
    case = await get_case(db, actor, case_id, for_update=True)
    alarm = await db.get(Alarm, alarm_id)
    if alarm is None or alarm.organization_id != case.organization_id or alarm.tenant_id != case.tenant_id:
        raise NotFound("alarm_not_found", "Alarm not found in this organization.")
    if alarm.case_id is not None:
        raise Conflict("alarm_in_case", "The alarm is already in a case: take it out first.")
    if alarm.duplicate_of is not None:
        raise Invalid("alarm_is_duplicate", "A duplicate follows the alarm it repeats: add that one.")
    await _bump(db, case, version)
    alarm = (await lock_alarms(db, [alarm.id, *await alarms_in(db, [case.id])]))[alarm.id]
    if alarm.state not in OPEN_STATES:
        ref = alarm_label(alarm)
        raise Invalid("case_alarm_closed", f"The alarm {ref} is closed.", ref=ref)
    await db.execute(delete(CaseExclusion).where(CaseExclusion.case_id == case.id, CaseExclusion.alarm_id == alarm.id))
    if not await join(db, case, alarm, status="confirmed", reason="manual", by=actor.name or actor.label or "", actor=actor):
        raise Conflict("alarm_in_case", "This alarm is already in a case.")  # joined another case meanwhile
    await _manual(db, case)
    await refresh(db, case)
    # As when two cases are merged: its verdict knows nothing of this alarm. A new one where the investigations start on their
    # own; elsewhere the analyst asks for it.
    from app.cases import case_runs, left_out
    if run_id := await case_runs.request_verdict(db, case):
        db.info.setdefault(left_out.STARTED, []).append(run_id)
    return case


async def merge_proposals(db: AsyncSession, case: Case) -> list[dict[str, Any]]:
    """The open proposals to merge another case with this one (an alarm matched both)."""
    rows = (await db.scalars(select(CaseMergeProposal).where(
        CaseMergeProposal.status == "open",
        or_(CaseMergeProposal.case_id == case.id, CaseMergeProposal.other_case_id == case.id)))).all()
    others = {c.id: c for c in (await db.scalars(select(Case).where(Case.id.in_(
        [p.other_case_id if p.case_id == case.id else p.case_id for p in rows])))).all()} if rows else {}
    refs = {a.id: a.external_ref for a in (await db.scalars(select(Alarm).where(
        Alarm.id.in_([p.alarm_id for p in rows if p.alarm_id])))).all()} if rows else {}
    out = []
    for p in rows:
        other = others.get(p.other_case_id if p.case_id == case.id else p.case_id)
        if other is not None:
            out.append({"id": str(p.id), "case_id": str(other.id), "ref": case_label(other), "title": other.title,
                        "name": other.name, "subjects": other.subjects or [],
                        "version": other.version, "alarm_ref": refs.get(p.alarm_id), "created_at": p.created_at})
    return out


async def dismiss_merge(db: AsyncSession, actor: Actor, case_id: uuid.UUID, proposal_id: uuid.UUID) -> None:
    case = await get_case(db, actor, case_id)
    res = await db.execute(update(CaseMergeProposal).where(
        CaseMergeProposal.id == proposal_id, CaseMergeProposal.status == "open",
        or_(CaseMergeProposal.case_id == case.id, CaseMergeProposal.other_case_id == case.id))
        .values(status="dismissed", decided_label=actor.name or actor.label, updated_at=func.now()))
    if res.rowcount != 1:
        raise NotFound("merge_proposal_not_found", "This proposal no longer exists.")
    await audit.record(db, actor, "case.merge.dismissed", tenant_id=case.tenant_id, target_type="case",
                       target_id=case.id, target_label=case_label(case), changes={"proposal_id": str(proposal_id)})


async def context_for(db: AsyncSession, alarm: Alarm, limit: int = 15, alone: bool = False) -> dict[str, Any] | None:
    """For the investigation: the other alarms of the alarm's case, in time order, with their entities. `alone`: for an
    analysis made for the case, which is about its own alarm (app.cases.analyses)."""
    if alarm.case_id is None:
        return None
    case = await db.get(Case, alarm.case_id)
    if case is None:
        return None
    others = [a for a in await case_alarms(db, case.id) if a.id != alarm.id and a.duplicate_of is None][:limit]
    ents: dict[uuid.UUID, list[str]] = {}
    if others:
        for e in (await db.scalars(select(AlarmEntity).where(AlarmEntity.alarm_id.in_([a.id for a in others])))).all():
            ents.setdefault(e.alarm_id, []).append(f"{e.type}: {e.value[:200]}")
    return {"case": case_label(case),
            "note": ("The alarm is part of a case. This investigation is about this alarm, and those in "
                     "`chain_candidates` when there are any: the others have an investigation of their own, and another one "
                     "then decides what links them. Use them as context, do not investigate them." if alone else
                     "The alarm is part of a case: investigate it with the other alarms as one story, in time order. "
                     "Alarms `to_verify` are assessed through `chain_candidates`."),
            "other_alarms": [{"ref": a.external_ref, "title": a.title[:300], "rule": a.rule_name, "severity": a.severity,
                              "state": a.state, "outcome": a.outcome, "role": a.case_role,
                              "in_case": a.case_status or "confirmed",
                              "created_at": a.created_at.isoformat(),
                              "first_event_at": a.first_event_at.isoformat() if a.first_event_at else None,
                              "from_this_alarm": position(a.first_event_at or a.created_at,
                                                          alarm.first_event_at or alarm.created_at),
                              "entities": ents.get(a.id, [])[:15]} for a in others]}


async def view_counts(db: AsyncSession, actor: Actor, **filters: Any) -> dict[str, int]:
    """The cases of every view with the list's other filters applied. One query, as that of the alarms' (`view_counts`)."""
    run = (select(AiRun.status, AiRun.review_state)
           .where(standing.of_row(Case), AiRun.kind == "investigation", standing.counts())
           .order_by(AiRun.created_at.desc()).limit(1).correlate(Case).lateral())
    open_ = [v for v in VIEWS if v != "all"]
    counted = [func.count(Case.id).filter(true(), *_view_conditions(v, actor, run.c.status, run.c.review_state)).label(v)
               for v in open_]
    query = _scoped(actor, select(*counted).select_from(Case).join(Organization, Organization.id == Case.organization_id)
                    .outerjoin(run, true()).where(Case.state != "closed"))
    whole = _listed(actor, "all", func.count(Case.id), **filters).scalar_subquery().label("all")
    row = (await db.execute(select(_filtered(query, actor, **filters).subquery(), whole))).mappings().one()
    return {v: int(row[v]) for v in VIEWS}


async def severity_counts(db: AsyncSession, actor: Actor, view: str, **filters: Any) -> dict[str, int]:
    rows = dict((await db.execute(_listed(actor, view, Case.severity, func.count(Case.id), **filters)
                                  .group_by(Case.severity))).all())
    return {s: int(rows.get(s, 0)) for s in SEVERITIES}


async def trend(db: AsyncSession, actor: Actor, organization_id: list[uuid.UUID] | None = None) -> dict[str, Any]:
    """The band above the cases table: open cases by severity, how many are to verify, opened per hour in the
    last 24 hours (oldest first) and confirmed in 24h; of the given organizations only, when the page is filtered by some."""
    def base(*columns):
        query = _scoped(actor, select(*columns))
        return query.where(Case.organization_id.in_(organization_id)) if organization_id else query

    start = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(hours=TREND_HOURS - 1)
    hour = func.date_trunc("hour", Case.created_at)
    open_case = Case.state != "closed"
    # To verify, as the view: also a confirmed case that alarms joined since.
    by_sev = dict((await db.execute(base(Case.severity, func.count(Case.id))
                                    .where(open_case).group_by(Case.severity))).all())
    to_verify = await db.scalar(base(func.count(Case.id))
                                .where(open_case, or_(Case.status == "to_verify", _to_verify())))
    opened = {k.astimezone(UTC): int(v) for k, v in (await db.execute(
        base(hour, func.count(Case.id)).where(Case.created_at >= start).group_by(hour))).all()}
    by_hour = [opened.get(start + timedelta(hours=i), 0) for i in range(TREND_HOURS)]
    confirmed = await db.scalar(base(func.count(Case.id)).where(Case.status == "confirmed", select(AiRun.id).where(
        AiRun.case_id == Case.id, AiRun.review_state == "approved", AiRun.reviewed_at >= start).exists()))
    return {"open_by_severity": {s: int(by_sev.get(s, 0)) for s in SEVERITIES},
            "to_verify": int(to_verify or 0), "opened_by_hour": by_hour,
            "opened_24h": sum(by_hour), "confirmed_24h": int(confirmed or 0)}
