"""Grouping at arrival (docs/DESIGN.md, *Cases: grouped at arrival, confirmed by the analyst*).

A scheduler job looks at each new alarm once (`grouping_checked_at`), after duplicate detection and before automatic
investigations, outside the ingestion transaction. An open alarm, not a duplicate and in no case, that shares one of
the organization's grouping entities (setting `group_entities`; any form of an account or host: app.cases.keys,
hubs excluded, counted within `idle_hours` of the alarm) with alarms of the same organization:

- joins the open case they are in, as to verify, when the case's last alarm is within `idle_hours` of it and the case
  is younger than `max_age_days` and has fewer than `max_alarms` (times on the event time; a public IP counts only
  within `ip_window_hours` of the alarm that has it, a host within `host_window_hours`, any other value within
  `idle_hours`, also in a case that is still going on); with two such cases it joins the one with more values in
  common, and merging the other is proposed (never done);
- for a case that is closed, too old or full: a new case linked to it ("continues CASE-n"), or with
  `closed_case` = `reopen`, the closed case itself when it is neither too old nor full;
- with no case, but open alarms in no case that match: a new case to verify with them, which begins with the earliest;
- an alarm never rejoins a case it was taken out of.

A grouping starts the case's investigation (app.cases.case_runs). A failure leaves the alarm alone, is logged as
`case.grouping.failed`, and never stops the job.
"""

import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import runs as ai_runs
from app.ai import settings as ai_settings
from app.cases import case_runs
from app.cases.keys import MACHINE, sharing
from app.cases.locks import lock_alarms, lock_cases
from app.cases.membership import case_label, excluded_cases, is_open, join, members, new_case, propose_merge, refresh
from app.cases.timing import EVENT_AT, event_at
from app.core.logging import emit, emit_error
from app.domain.alarm_states import OPEN_STATES
from app.guardrails import events as guardrail_events
from app.models import Alarm, AlarmEntity, Case, JournalEntry

BATCH = 200
MAX_SECONDS = 15.0  # then the other jobs of the scheduler have their turn (and its lock, 30 s, is renewed)
# Which entity types each grouping entity covers.
TYPES = {"account": ("account", "user"), "host": ("host", "device"), "ip": ("ip",), "mailbox": ("mailbox",)}


def now() -> datetime:
    return datetime.now(UTC)


async def run(db: AsyncSession) -> dict[str, int]:
    """Scheduler (platform scope): the alarms not yet looked at, oldest first, each in its own transaction (locks
    are held for one alarm, never for the batch)."""
    ids = list((await db.scalars(select(Alarm.id).where(Alarm.grouping_checked_at.is_(None))
                                 .order_by(Alarm.created_at, Alarm.id).limit(BATCH))).all())
    await db.commit()
    checked, grouped, started = 0, 0, 0
    began = time.monotonic()
    for alarm_id in ids:
        if time.monotonic() - began > MAX_SECONDS:
            break  # the rest at the next pass
        checked += 1
        run_id = None
        try:
            async with db.begin_nested():
                outcome = await group(db, alarm_id)
                grouped += bool(outcome.get("case_id"))
                run_id = outcome.get("run_id")
        except Exception as exc:  # noqa: BLE001 - the alarm stays alone; grouping is best effort
            emit_error("case.grouping.failed", exc, alarm_id=str(alarm_id))
        await db.execute(update(Alarm).where(Alarm.id == alarm_id).values(grouping_checked_at=now()))
        await db.commit()
        if run_id:
            started += 1
            await ai_runs.enqueue(run_id)
    return {"checked": checked, "grouped": grouped, "investigations": started}


async def group(db: AsyncSession, alarm_id: uuid.UUID) -> dict[str, Any]:
    """Group one alarm (in the caller's transaction). Returns the case it joined and the run it started, if any.
    Read first without locks; the cases it touches are then locked before the alarm (app/cases/locks.py)."""
    alarm = await db.scalar(select(Alarm).where(Alarm.id == alarm_id))
    if alarm is None or alarm.duplicate_of is not None or alarm.case_id is not None or alarm.state not in OPEN_STATES:
        return {}
    conf = await ai_settings.resolve(db, alarm.tenant_id, alarm.organization_id)
    rules = conf.values["correlation"]
    if not rules["enabled"] or not rules["grouping"] or not rules["group_entities"]:
        return {}
    types = tuple(t for e in rules["group_entities"] for t in TYPES.get(e, ()))
    entities = [(e.type, e.value) for e in (await db.scalars(
        select(AlarmEntity).where(AlarmEntity.alarm_id == alarm.id))).all()]
    at = event_at(alarm)
    idle = timedelta(hours=rules["idle_hours"])
    windows = {"ip": timedelta(hours=rules["ip_window_hours"])} | dict.fromkeys(
        MACHINE, timedelta(hours=rules["host_window_hours"]))
    max_age = timedelta(days=rules["max_age_days"])
    # Alarms of the organization near in event time: open ones, and closed ones still in a case (a closed case).
    shared = await sharing(db, entities, Alarm.organization_id == alarm.organization_id, Alarm.id != alarm.id,
                           Alarm.duplicate_of.is_(None), EVENT_AT >= at - max(idle, max_age), EVENT_AT <= at + idle,
                           or_(Alarm.state.in_(OPEN_STATES), Alarm.case_id.is_not(None)),
                           types=types, hub=rules["hub_threshold"], hub_between=(at - idle, at + idle))
    if not shared:
        return {}
    others = {a.id: a for a in (await db.scalars(select(Alarm).where(Alarm.id.in_(list(shared))))).all()}
    near = {}
    before: dict[uuid.UUID, int] = {}  # by case: the accounts and mailboxes it had longer ago
    for other_id, labels in shared.items():
        other = others[other_id]
        gap = abs(event_at(other) - at)
        # A public IP and a host link only within a window of their own (a server is in the alarms of many people: days
        # apart it would chain unrelated ones into one case); accounts and mailboxes within the idle time.
        kept = [x for x in labels if gap <= windows.get(x.split(":", 1)[0], idle)]
        if kept:
            near[other_id] = kept
        elif other.case_id is not None:
            people = sum(x.split(":", 1)[0] not in windows for x in labels)
            before[other.case_id] = before.get(other.case_id, 0) + people
    if not near and not any(before.values()):
        return {}
    excluded = await excluded_cases(db, alarm.id)
    by_case: dict[uuid.UUID, int] = {}
    for other_id, labels in near.items():
        cid = others[other_id].case_id
        if cid is not None and cid not in excluded:
            by_case[cid] = by_case.get(cid, 0) + len(labels)
    eligible: list[tuple[int, Case]] = []
    stale: list[tuple[int, Case, str]] = []
    for cid, score in (before | by_case).items():
        if not score or cid in excluded:
            continue
        case = await db.get(Case, cid)
        if case is None:
            continue
        state = await _state(db, case, at, idle, max_age, rules["max_alarms"])
        if state == "open":
            if cid in by_case:  # one still going on takes what is near its alarms in time, not what it had days ago
                eligible.append((score, case))
        else:
            stale.append((score, case, state))
    if eligible:
        eligible.sort(key=lambda x: (-x[0], abs((case_last(x[1]) - at).total_seconds())))
        case = eligible[0][1]
        await lock_cases(db, [c.id for _, c in eligible])  # the case it joins and those it proposes to merge
        if not await _still_alone(db, alarm.id):
            return {}
        await join(db, case, alarm, status="to_verify", reason="grouping")
        for _, other in eligible[1:]:
            await propose_merge(db, case, other, alarm)
        await refresh(db, case)
        return {"case_id": case.id, "run_id": await case_runs.request_assessment(db, case)}
    continues: Case | None = None
    if stale:
        stale.sort(key=lambda x: -x[0])
        _, previous, state = stale[0]
        young = at - (previous.first_event_at or previous.created_at) <= max_age
        room = len(await members(db, previous.id)) < rules["max_alarms"]
        if state == "full":
            guardrail_events.record(db, "max_alarms", tenant_id=alarm.tenant_id, organization_id=alarm.organization_id,
                                    alarm_id=alarm.id, detail=case_label(previous))
        await lock_cases(db, [previous.id])  # joined again, or continued (what follows refers to it)
        if not await _still_alone(db, alarm.id):
            return {}
        if state == "closed" and rules["closed_case"] == "reopen" and young and room:
            await join(db, previous, alarm, status="to_verify", reason="reopen")
            await refresh(db, previous)
            return {"case_id": previous.id, "run_id": await case_runs.request_assessment(db, previous)}
        continues = previous
    alone = [others[i] for i in near if others[i].case_id is None and others[i].state in OPEN_STATES
             and abs(event_at(others[i]) - at) <= idle]
    if not alone:
        if continues is not None:
            await _follow(db, alarm, continues)
        return {}
    alone.sort(key=lambda a: (-len(near[a.id]), abs((event_at(a) - at).total_seconds()), str(a.id)))
    picked = [alarm.id, *[a.id for a in alone[:rules["max_alarms"] - 1]]]
    # Locked and read again: an alarm another writer put in a case meanwhile stays out (and never begins this case).
    fresh = list((await lock_alarms(db, picked)).values())
    group_ = sorted([a for a in fresh if a.case_id is None and a.duplicate_of is None
                     and (a.id == alarm.id or a.state in OPEN_STATES)], key=lambda a: (event_at(a), str(a.id)))
    if len(group_) < 2:
        if continues is not None and group_:
            await _follow(db, alarm, continues)
        return {}
    first = group_[0]
    if continues is None:  # an alarm that was alone followed one
        followed = next((a.follows_case_id for a in group_ if a.follows_case_id), None)
        continues = await db.get(Case, followed) if followed else None
    case = await new_case(db, first, reason="grouping", continues=continues)
    for a in group_:
        await join(db, case, a, status="to_verify", reason="grouping")
    await refresh(db, case)
    emit("case.grouped", case_id=str(case.id), alarms=len(group_))
    return {"case_id": case.id, "run_id": await case_runs.request_assessment(db, case)}


async def _follow(db: AsyncSession, alarm: Alarm, case: Case) -> None:
    """The alarm belongs with a case that takes no more, and no other alarm is there to continue it: it stays an alarm,
    with that case on its page; the next alarm that shares something with it makes the case that continues it."""
    await db.execute(update(Alarm).where(Alarm.id == alarm.id).values(follows_case_id=case.id))
    db.add(JournalEntry(tenant_id=alarm.tenant_id, alarm_id=alarm.id, author_label="Nexum", type="enrichment",
                        body=f"Related to case {case_label(case)}, which takes no more alarms.",
                        details={"event": "case_follows", "case_id": str(case.id), "case": case_label(case)}))


async def _still_alone(db: AsyncSession, alarm_id: uuid.UUID) -> bool:
    """The alarm, locked after its cases and read again: still open, alone and no occurrence."""
    alarm = (await lock_alarms(db, [alarm_id])).get(alarm_id)
    return (alarm is not None and alarm.case_id is None and alarm.duplicate_of is None
            and alarm.state in OPEN_STATES)


def case_last(case: Case) -> datetime:
    return case.last_event_at or case.created_at


async def _state(db: AsyncSession, case: Case, at: datetime, idle: timedelta, max_age: timedelta,
                 max_alarms: int) -> str:
    """open: the alarm may join; closed, old or full: a case continues it."""
    if not await is_open(db, case.id):
        return "closed"
    first = case.first_event_at or case.created_at
    if at - first > max_age:
        return "old"
    if len(await members(db, case.id)) >= max_alarms:
        return "full"
    if at - case_last(case) > idle:
        return "old"
    return "open"


__all__ = ["run", "group"]
