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
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import runs as ai_runs
from app.ai import settings as ai_settings
from app.cases import case_runs
from app.cases.keys import MACHINE, sharing
from app.cases.locks import lock_alarms, lock_cases
from app.cases.membership import case_label, excluded_cases, followed, is_open, join, new_case, propose_merge, refresh, size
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
        run_id, later = None, False
        try:
            async with db.begin_nested():
                outcome = await group(db, alarm_id)
                grouped += bool(outcome.get("case_id"))
                run_id, later = outcome.get("run_id"), bool(outcome.get("later"))
        except Exception as exc:  # noqa: BLE001 - the alarm stays alone; grouping is best effort
            emit_error("case.grouping.failed", exc, alarm_id=str(alarm_id))
        if not later:
            await db.execute(update(Alarm).where(Alarm.id == alarm_id).values(grouping_checked_at=now()))
        await db.commit()
        if run_id:
            started += 1
            await ai_runs.enqueue(run_id)
    return {"checked": checked, "grouped": grouped, "investigations": started}


@dataclass
class Match:
    """What an alarm shares with others of its organization, near it in time."""
    at: datetime
    others: dict[uuid.UUID, Alarm]
    near: dict[uuid.UUID, list[str]]  # by alarm: the entities it has in common, within their windows
    before: dict[uuid.UUID, int]      # by alarm of a case: the accounts and mailboxes in common longer ago

    def cases(self, excluded: set[uuid.UUID]) -> tuple[dict[uuid.UUID, int], dict[uuid.UUID, int]]:
        """The entities in common with each case: near in time, and longer ago."""
        near: dict[uuid.UUID, int] = {}
        before: dict[uuid.UUID, int] = {}
        for scores, found in ((near, {i: len(x) for i, x in self.near.items()}), (before, self.before)):
            for other_id, score in found.items():
                case_id = self.others[other_id].case_id
                if case_id is not None and case_id not in excluded and score:
                    scores[case_id] = scores.get(case_id, 0) + score
        return near, before


async def _others(db: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, Alarm]:
    """As they are in the database now."""
    return {a.id: a for a in (await db.scalars(select(Alarm).where(Alarm.id.in_(ids))
                                               .execution_options(populate_existing=True))).all()}


async def _matches(db: AsyncSession, alarm: Alarm, rules: dict[str, Any]) -> Match | None:
    types = tuple(t for e in rules["group_entities"] for t in TYPES.get(e, ()))
    entities = [(e.type, e.value) for e in (await db.scalars(
        select(AlarmEntity).where(AlarmEntity.alarm_id == alarm.id))).all()]
    at = event_at(alarm)
    idle = timedelta(hours=rules["idle_hours"])
    windows = {"ip": timedelta(hours=rules["ip_window_hours"])} | dict.fromkeys(
        MACHINE, timedelta(hours=rules["host_window_hours"]))
    # Alarms of the organization near in event time: open ones, and closed ones still in a case (a closed case).
    shared = await sharing(db, entities, Alarm.organization_id == alarm.organization_id, Alarm.id != alarm.id,
                           Alarm.duplicate_of.is_(None), EVENT_AT >= at - max(idle, timedelta(days=rules["max_age_days"])),
                           EVENT_AT <= at + idle, or_(Alarm.state.in_(OPEN_STATES), Alarm.case_id.is_not(None)),
                           types=types, hub=rules["hub_threshold"], hub_between=(at - idle, at + idle))
    if not shared:
        return None
    found = Match(at, await _others(db, list(shared)), {}, {})
    for other_id, labels in shared.items():
        other = found.others.get(other_id)
        if other is None:
            continue
        gap = abs(event_at(other) - at)
        # A public IP and a host link only within a window of their own (a server is in the alarms of many people: days
        # apart it would chain unrelated ones into one case); accounts and mailboxes within the idle time.
        kept = [x for x in labels if gap <= windows.get(x.split(":", 1)[0], idle)]
        if kept:
            found.near[other_id] = kept
        elif other.case_id is not None:
            found.before[other_id] = sum(x.split(":", 1)[0] not in windows for x in labels)
    return found if found.near or any(found.before.values()) else None


async def group(db: AsyncSession, alarm_id: uuid.UUID) -> dict[str, Any]:
    """Group one alarm (in the caller's transaction). Returns the case it joined and the run it started, if any; or
    `later`, when what it matches is moving between cases: the next pass looks at it again. What it matches is found without
    locks; the cases are then locked, before the alarm (app/cases/locks.py), and read again: what is decided is decided on
    them as they are."""
    alarm = await db.scalar(select(Alarm).where(Alarm.id == alarm_id))
    if alarm is None or alarm.duplicate_of is not None or alarm.case_id is not None or alarm.state not in OPEN_STATES:
        return {}
    conf = await ai_settings.resolve(db, alarm.tenant_id, alarm.organization_id)
    rules = conf.values["correlation"]
    if not rules["enabled"] or not rules["grouping"] or not rules["group_entities"]:
        return {}
    found = await _matches(db, alarm, rules)
    if found is None:
        return {}
    held = await lock_cases(db, {a.case_id for a in found.others.values()})
    found.others = await _others(db, list(found.others))
    if any(a.case_id is not None and a.case_id not in held for a in found.others.values()):
        return {"later": True}
    found.near = {i: x for i, x in found.near.items() if i in found.others and (
        found.others[i].case_id is not None or found.others[i].state in OPEN_STATES)}
    found.before = {i: x for i, x in found.before.items() if i in found.others}
    at, idle, max_age = found.at, timedelta(hours=rules["idle_hours"]), timedelta(days=rules["max_age_days"])
    by_case, before = found.cases(await excluded_cases(db, alarm.id))
    eligible: list[tuple[int, Case]] = []
    stale: list[tuple[int, Case, str]] = []
    for cid, score in (before | by_case).items():
        case = await db.get(Case, cid, populate_existing=True)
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
        if state == "full":
            guardrail_events.record(db, "max_alarms", tenant_id=alarm.tenant_id, organization_id=alarm.organization_id,
                                    alarm_id=alarm.id, detail=case_label(previous))
        if not await _still_alone(db, alarm.id):
            return {}
        if state == "closed" and rules["closed_case"] == "reopen" and young \
                and await size(db, previous.id) < rules["max_alarms"]:
            await join(db, previous, alarm, status="to_verify", reason="reopen")
            await refresh(db, previous)
            return {"case_id": previous.id, "run_id": await case_runs.request_assessment(db, previous)}
        continues = previous
    alone = [a for i in found.near if (a := found.others[i]).case_id is None and a.state in OPEN_STATES
             and abs(event_at(a) - at) <= idle]
    if not alone:
        if continues is not None:
            await _follow(db, alarm, continues)
        return {}
    alone.sort(key=lambda a: (-len(found.near[a.id]), abs((event_at(a) - at).total_seconds()), str(a.id)))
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
        continues = await followed(db, group_)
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
    if await size(db, case.id) >= max_alarms:
        return "full"
    if at - case_last(case) > idle:
        return "old"
    return "open"


__all__ = ["run", "group"]
