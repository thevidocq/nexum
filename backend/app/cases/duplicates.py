"""Duplicates at ingestion, by a fixed rule: a new alarm that is identical to an open alarm of the same organization
created before it, with events within the window (setting `duplicate_window_hours`, on the event time: app.cases.timing),
repeats it. Identical (`identical`): the same detection (the rule, or the title when the source has no rule) on the same
entities, all of them. The same alarm on another host, account, address or file is another fact: the verdict of one (the
user's VPN) would close the other (an attack) without a look at it. With the guardrail `duplicate_address` off, public IP
addresses are left out of the comparison. The same rule decides which alarms of a case share an analysis
(app.cases.analyses).
The new alarm gets `duplicate_of` (the first alarm of the series), joins its case if it has one, and is not
investigated on its own: it is closed as a duplicate when the verdict of the alarm it repeats is approved
(app.investigation.review). When the source later adds to it something that the first does not have, it leaves the series
(`recheck`).

Generic values alone never make a duplicate: private, loopback and link-local IP addresses, values shorter than 3
characters, and values in more than `hub_threshold` detections in the window (gateways, scanners). Values match by
app.cases.keys (an account as UPN, DOMAIN\\name or bare name; a host as short name or FQDN). Every detection has its
audit record and a journal entry on the alarm, in the ingestion transaction.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import settings as ai_settings
from app.cases.keys import (
    MAX_FANOUT,
    ROW_CAP,
    entities_of,
    having,
    joinable,
    keys,
    public_addresses,
    same_entities,
    sharing,
    within,
)
from app.cases.timing import EVENT_AT, event_at
from app.connectors.base import NormalizedAlarm
from app.core.logging import emit
from app.domain.alarm_states import OPEN_STATES, state_after_separate
from app.guardrails import rules as guardrail_rules
from app.models import Alarm, AlarmEntity, Connector, JournalEntry
from app.services import audit
from app.services.context import system_actor

WINDOW = timedelta(hours=24)  # the default of `duplicate_window_hours`


def detection(alarm: Alarm | NormalizedAlarm) -> str:
    return (alarm.rule_name or alarm.title or "").strip().lower()


Entities = list[tuple[str, str]]


def _compared(entities: Entities, by_address: bool) -> Entities:
    """The entities that tell two alarms apart: with `by_address` off, not their public addresses."""
    return entities if by_address else [e for e in entities if not public_addresses([e])]


def identical(one: Alarm | NormalizedAlarm, other: Alarm | NormalizedAlarm, mine: Entities, theirs: Entities,
              by_address: bool = True) -> bool:
    """The same detection on the same entities, all of them: nothing that a second investigation could look at."""
    what = detection(one)
    return bool(what) and what == detection(other) and same_entities(_compared(mine, by_address), _compared(theirs, by_address))


def alarm_label(alarm: Alarm) -> str:
    return alarm.external_ref or str(alarm.id)


async def detect(db: AsyncSession, connector: Connector, alarm_ids: list[uuid.UUID]) -> int:
    """Mark the newly imported alarms that repeat an open one (in the caller's transaction). Returns how many."""
    if not alarm_ids:
        return 0
    conf = await ai_settings.resolve(db, connector.tenant_id, connector.organization_id)
    rules = conf.values["correlation"]
    if not rules["enabled"]:
        return 0
    alone = await guardrail_rules.active(db, connector.organization_id, guardrail_rules.NO_DUPLICATE)
    found = 0
    for alarm_id in alarm_ids:
        alarm = await db.get(Alarm, alarm_id)
        if alarm is None or alarm.duplicate_of is not None or alarm.state != "new":
            continue
        original = await _original(db, alarm, timedelta(hours=rules["duplicate_window_hours"]), rules["hub_threshold"],
                                   conf.values["guardrails"]["duplicate_address"])
        if original is None:
            continue
        if held := await guardrail_rules.first_match(db, alone, alarm):  # handled on its own, never closed with another
            guardrail_rules.record_on(db, held, guardrail_rules.NO_DUPLICATE, alarm)
            continue
        # The series' first is locked and read again: closed meanwhile (its close_for could not see this alarm),
        # it starts no series; while locked, a close waits and then closes this alarm with it.
        original = await db.scalar(select(Alarm).where(
            Alarm.id == original.id, Alarm.state.in_(OPEN_STATES), Alarm.duplicate_of.is_(None))
            .with_for_update(read=True).execution_options(populate_existing=True))
        if original is None:
            continue
        if await mark(db, alarm, original, rules["duplicate_window_hours"]):
            found += 1
    return found


async def recheck(db: AsyncSession, connector: Connector, alarm_ids: list[uuid.UUID]) -> int:
    """The occurrences that the source changed and that now have an entity the first of their series does not have: nobody
    would look at it. Each is an alarm of its own again, grouped and investigated as a new one (in the caller's
    transaction, which has locked them). Returns how many."""
    if not alarm_ids:
        return 0
    changed = list((await db.scalars(select(Alarm).where(
        Alarm.id.in_(alarm_ids), Alarm.state == "in_series", Alarm.duplicate_of.is_not(None)))).all())
    if not changed:
        return 0
    conf = await ai_settings.resolve(db, connector.tenant_id, connector.organization_id)
    by_address = conf.values["guardrails"]["duplicate_address"]
    entities = await entities_of(db, {x for a in changed for x in (a.id, a.duplicate_of) if x})
    apart = 0
    for a in changed:
        first = a.duplicate_of
        if within(_compared(entities.get(a.id, []), by_address), _compared(entities.get(first, []), by_address)):
            continue
        state = state_after_separate(a.owner_id)
        res = await db.execute(update(Alarm).where(Alarm.id == a.id, Alarm.state == "in_series", Alarm.duplicate_of == first)
                               .values(duplicate_of=None, state=state, case_id=None, case_role=None, case_status=None,
                                       grouping_checked_at=None, version=Alarm.version + 1))
        if res.rowcount != 1:
            continue
        apart += 1
        db.add(JournalEntry(tenant_id=a.tenant_id, alarm_id=a.id, author_label="Nexum", type="state_change",
                            body="Separated from its series: the source added entities that its first alarm does not have.",
                            details={"event": "separated", "user": "Nexum", "original": str(first)}))
        await audit.record(db, system_actor(), "alarm.duplicate.separated", tenant_id=a.tenant_id, target_type="alarm",
                           target_id=a.id, target_label=(alarm_label(a) + " " + a.title[:200]).strip(),
                           changes={"duplicate_of": [str(first), None], "state": ["in_series", state]})
    return apart


async def may_repeat(db: AsyncSession, connector: Connector, new: list[NormalizedAlarm]) -> set[uuid.UUID]:
    """The open alarms that these new ones may turn out to repeat: for the import to lock them with the other alarms of
    the page, in one order, before `detect` decides. Only those: every other alarm stays free for the analysts."""
    conf = await ai_settings.resolve(db, connector.tenant_id, connector.organization_id)
    rules = conf.values["correlation"]
    by_address = conf.values["guardrails"]["duplicate_address"]
    asked = [(a, a.first_event_at or datetime.now(UTC), [(e.type, e.value) for e in a.entities]) for a in new]
    mine = {k for _, _, own in asked for e in own for k in keys(*e)}
    if not rules["enabled"] or not mine:
        return set()
    window = timedelta(hours=rules["duplicate_window_hours"])
    name = func.lower(func.btrim(func.coalesce(func.nullif(Alarm.rule_name, ""), Alarm.title)))
    rows = (await db.execute(
        select(EVENT_AT, func.coalesce(Alarm.duplicate_of, Alarm.id)).join(AlarmEntity, AlarmEntity.alarm_id == Alarm.id)
        .where(Alarm.organization_id == connector.organization_id, Alarm.state.in_(OPEN_STATES),
               name.in_({detection(a) for a in new}), EVENT_AT >= min(at for _, at, _ in asked) - window,
               EVENT_AT <= max(at for _, at, _ in asked) + window, having(mine)).distinct().limit(ROW_CAP))).all()
    if not rows:
        return set()
    times: dict[uuid.UUID, list[datetime]] = {}
    for at, first in rows:
        times.setdefault(first, []).append(at)
    firsts = (await db.scalars(select(Alarm).where(Alarm.id.in_(list(times))).order_by(Alarm.created_at, Alarm.id))).all()
    entities = await entities_of(db, times)
    out: set[uuid.UUID] = set()
    for a, at, own in asked:
        first = next((f for f in firsts if any(abs(t - at) <= window for t in times[f.id])
                      and identical(a, f, own, entities.get(f.id, []), by_address)), None)  # as `_original`
        if first is not None:
            out.add(first.id)
    return out


async def _original(db: AsyncSession, alarm: Alarm, window: timedelta = WINDOW, hub: int = MAX_FANOUT,
                    by_address: bool = True) -> Alarm | None:
    """The first open alarm of the same series, if the alarm repeats one. "First" is by creation, then by id: alarms
    imported together (the same instant) still have one first, never each other or themselves. The alarm is compared with
    the first of each series, which the others of it repeat; the window is from any of them, so a series goes on."""
    mine = (await entities_of(db, [alarm.id])).get(alarm.id, [])
    at = event_at(alarm)
    shared = await sharing(db, mine, Alarm.organization_id == alarm.organization_id,
                           Alarm.state.in_(OPEN_STATES), EVENT_AT >= at - window, EVENT_AT <= at + window,
                           or_(Alarm.created_at < alarm.created_at,
                               and_(Alarm.created_at == alarm.created_at, Alarm.id < alarm.id)), types=None, hub=hub)
    if not shared:
        return None
    first_of = select(func.coalesce(Alarm.duplicate_of, Alarm.id)).where(Alarm.id.in_(list(shared)))
    firsts = [a for a in (await db.scalars(select(Alarm).where(
        Alarm.id.in_(first_of), Alarm.id != alarm.id, Alarm.state.in_(OPEN_STATES), Alarm.duplicate_of.is_(None))
        .order_by(Alarm.created_at, Alarm.id))).all() if detection(a) == detection(alarm)]
    entities = await entities_of(db, [a.id for a in firsts])
    return next((a for a in firsts if identical(alarm, a, mine, entities.get(a.id, []), by_address)), None)


async def mark(db: AsyncSession, alarm: Alarm, original: Alarm, hours: int) -> bool:
    """Make a new alarm an occurrence of the series' first; False when it is no longer new and alone (an analyst
    acted on it meanwhile): the state machine only goes from new to in_series."""
    values: dict = {"duplicate_of": original.id, "state": "in_series", "version": Alarm.version + 1}
    if original.case_id is not None:
        values["case_id"] = original.case_id
        values["case_status"] = original.case_status
    res = await db.execute(update(Alarm).where(Alarm.id == alarm.id, Alarm.state == "new",
                                               Alarm.duplicate_of.is_(None)).values(**values))
    if res.rowcount != 1:
        return False
    # A series is one level deep: what repeated this alarm now repeats the series' first, in the first's case.
    moved = {k: v for k, v in values.items() if k in ("case_id", "case_status")}
    await db.execute(update(Alarm).where(Alarm.duplicate_of == alarm.id).values(
        duplicate_of=original.id, version=Alarm.version + 1, **moved))
    db.add(JournalEntry(tenant_id=alarm.tenant_id, alarm_id=alarm.id, author_label="Nexum", type="enrichment",
                        body=f"Duplicate of {alarm_label(original)}: same detection on the same entities within {hours} hours. "
                             "In series: closed when that alarm is closed or its verdict approved.",
                        details={"event": "duplicate_detected", "of": alarm_label(original), "of_id": str(original.id),
                                 "hours": hours}))
    await audit.record(db, system_actor(), "alarm.duplicate.detected", tenant_id=alarm.tenant_id, target_type="alarm",
                       target_id=alarm.id, target_label=(alarm_label(alarm) + " " + alarm.title[:200]).strip(),
                       changes={"duplicate_of": str(original.id)})
    return True


async def close_for(db: AsyncSession, alarm: Alarm, label: str, *, with_case: bool, send: bool,
                    why: str = "its verdict was approved", run_id: uuid.UUID | None = None) -> list[uuid.UUID]:
    """At the approval of the alarm's verdict, or when the alarm is closed (`why`): close the open alarms that repeat
    it (and, with `with_case`, those that repeat the other alarms the analyst confirmed in its case) as duplicates,
    each with its journal entry and audit record; with `send`, the source incident gets a comment and is closed too
    (sources that accept it), as an update of the approved investigation (`run_id`). Returns the closed alarms."""
    originals = [alarm.id]
    if with_case and alarm.case_id is not None:
        originals += list((await db.scalars(select(Alarm.id).where(Alarm.case_id == alarm.case_id,
                                                                   Alarm.duplicate_of.is_(None),
                                                                   Alarm.case_status == "confirmed"))).all())
    dups = list((await db.scalars(select(Alarm).where(Alarm.duplicate_of.in_(originals),
                                                      Alarm.state.in_(OPEN_STATES)))).all())
    refs = {a.id: alarm_label(a) for a in (await db.scalars(select(Alarm).where(Alarm.id.in_(originals)))).all()}
    closed: list[uuid.UUID] = []
    for d in dups:
        res = await db.execute(update(Alarm).where(Alarm.id == d.id, Alarm.state.in_(OPEN_STATES)).values(
            state="closed", outcome="duplicate", closed_at=func.now(), version=Alarm.version + 1))
        if res.rowcount != 1:
            continue
        of = refs.get(d.duplicate_of, str(d.duplicate_of))
        db.add(JournalEntry(tenant_id=d.tenant_id, alarm_id=d.id, author_label=label, type="state_change",
                            body=f"Closed as duplicate of {of}: {why}.",
                            details={"event": "closed", "from": d.state, "outcome": "duplicate",
                                     "duplicate_of": str(d.duplicate_of)}))
        await audit.record(db, system_actor(), "alarm.duplicate.closed", tenant_id=d.tenant_id, target_type="alarm",
                           target_id=d.id, target_label=(alarm_label(d) + " " + d.title[:200]).strip(),
                           changes={"state": [d.state, "closed"], "outcome": [None, "duplicate"],
                                    "duplicate_of": str(d.duplicate_of), "approved_by": label})
        if send and await _accepts(db, d):
            from app.sync import outbox  # the outbox builds on the alarm models; imported where it is used
            await outbox.add(db, d, comment=f"Duplicate of {of}: closed by Nexum when the verdict of {of} was approved.",
                             labels=("Duplicate",), created_label=label, run_id=run_id, close=f"Duplicate of {of}")
        closed.append(d.id)
    if closed:
        emit("alarm.duplicate.closed", alarm_id=str(alarm.id), closed=len(closed))
    return closed


async def _accepts(db: AsyncSession, alarm: Alarm) -> bool:
    from app.connectors import registry
    connector = await db.get(Connector, alarm.connector_id)
    plugin = registry.get(connector.type) if connector else None
    caps = plugin.capabilities if plugin else None
    return bool(caps and (caps.push_close or caps.push_comment or caps.push_labels))


__all__ = ["detect", "recheck", "mark", "close_for", "identical", "joinable", "detection", "MAX_FANOUT", "WINDOW"]
