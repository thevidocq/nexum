"""Duplicates at ingestion, by a fixed rule: a new alarm with the same detection (the rule, or the title when the
source has no rule) as an open alarm of the same organization created in the previous WINDOW, sharing one of its
entities, repeats it. The new alarm gets `duplicate_of` (the first alarm of the series), joins its case if it has
one, and is not investigated on its own: it is closed as a duplicate when the verdict of the alarm it repeats is
approved (app.investigation.review).

Generic values never make a duplicate: private, loopback and link-local IP addresses, values shorter than 3
characters, and values shared by more than MAX_FANOUT open alarms in the window (gateways, scanners). Every
detection has its audit record and a journal entry on the alarm, in the ingestion transaction.
"""

import ipaddress
import uuid
from datetime import timedelta

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import settings as ai_settings
from app.core.logging import emit
from app.domain.alarm_states import OPEN_STATES
from app.models import Alarm, AlarmEntity, Connector, JournalEntry
from app.services import audit
from app.services.context import system_actor

WINDOW = timedelta(hours=24)
# A value seen in more open alarms than this within the window (a VPN gateway, a scanner, a shared mailbox) says
# nothing about one story: it never joins alarms.
MAX_FANOUT = 15


def joinable(type_: str, value: str) -> bool:
    value = (value or "").strip()
    if len(value) < 3:
        return False
    if type_ == "ip":
        try:
            ip = ipaddress.ip_address(value)
        except ValueError:
            return False
        return ip.is_global
    return True


def detection(alarm: Alarm) -> str:
    return (alarm.rule_name or alarm.title or "").strip().lower()


def alarm_label(alarm: Alarm) -> str:
    return alarm.external_ref or str(alarm.id)


async def detect(db: AsyncSession, connector: Connector, alarm_ids: list[uuid.UUID]) -> int:
    """Mark the newly imported alarms that repeat an open one (in the caller's transaction). Returns how many."""
    if not alarm_ids:
        return 0
    conf = await ai_settings.resolve(db, connector.tenant_id, connector.organization_id)
    if not conf.values["correlation"]["enabled"]:
        return 0
    found = 0
    for alarm_id in alarm_ids:
        alarm = await db.get(Alarm, alarm_id)
        if alarm is None or alarm.duplicate_of is not None or alarm.state not in OPEN_STATES:
            continue
        original = await _original(db, alarm)
        if original is None:
            continue
        await mark(db, alarm, original)
        found += 1
    return found


async def _original(db: AsyncSession, alarm: Alarm) -> Alarm | None:
    """The first open alarm of the same series, if the alarm repeats one. "First" is by creation, then by id: alarms
    imported together (the same instant) still have one first, never each other or themselves."""
    values = {e.value.lower() for e in (await db.scalars(select(AlarmEntity).where(AlarmEntity.alarm_id == alarm.id))).all()
              if joinable(e.type, e.value)}
    if not values:
        return None
    since = alarm.created_at - WINDOW
    rows = (await db.execute(
        select(Alarm, AlarmEntity.type, AlarmEntity.value)
        .join(AlarmEntity, AlarmEntity.alarm_id == Alarm.id)
        .where(Alarm.organization_id == alarm.organization_id, Alarm.state.in_(OPEN_STATES),
               Alarm.created_at >= since,
               or_(Alarm.created_at < alarm.created_at, and_(Alarm.created_at == alarm.created_at, Alarm.id < alarm.id)),
               func.lower(AlarmEntity.value).in_(list(values)))
        .order_by(Alarm.created_at, Alarm.id).limit(300))).all()
    fanout: dict[str, set[uuid.UUID]] = {}
    for other, _, value in rows:
        fanout.setdefault(value.lower(), set()).add(other.id)
    mine = detection(alarm)
    for other, type_, value in rows:
        if joinable(type_, value) and len(fanout[value.lower()]) <= MAX_FANOUT and detection(other) == mine:
            if other.duplicate_of is None:
                return other
            first = await db.get(Alarm, other.duplicate_of)
            return first if first is not None and first.state in OPEN_STATES and first.id != alarm.id else other
    return None


async def mark(db: AsyncSession, alarm: Alarm, original: Alarm) -> None:
    values: dict = {"duplicate_of": original.id, "state": "in_series", "version": Alarm.version + 1}
    if original.case_id is not None:
        values["case_id"] = original.case_id
    await db.execute(update(Alarm).where(Alarm.id == alarm.id).values(**values))
    # A series is one level deep: what repeated this alarm now repeats the series' first.
    await db.execute(update(Alarm).where(Alarm.duplicate_of == alarm.id).values(
        duplicate_of=original.id, version=Alarm.version + 1))
    db.add(JournalEntry(tenant_id=alarm.tenant_id, alarm_id=alarm.id, author_label="Nexum", type="enrichment",
                        body=f"Duplicate of {alarm_label(original)}: same detection on the same entity within 24 hours. "
                             "In series: closed when that alarm is closed or its verdict approved.",
                        details={"event": "duplicate_detected", "of": alarm_label(original), "of_id": str(original.id)}))
    await audit.record(db, system_actor(), "alarm.duplicate.detected", tenant_id=alarm.tenant_id, target_type="alarm",
                       target_id=alarm.id, target_label=(alarm_label(alarm) + " " + alarm.title[:200]).strip(),
                       changes={"duplicate_of": str(original.id)})
    emit("alarm.duplicate.detected", alarm_id=str(alarm.id), duplicate_of=str(original.id))


async def close_for(db: AsyncSession, alarm: Alarm, label: str, *, with_case: bool, send: bool,
                    why: str = "its verdict was approved") -> list[uuid.UUID]:
    """At the approval of the alarm's verdict, or when the alarm is closed (`why`): close the open alarms that repeat
    it (and, with `with_case`, those that repeat the other alarms of its case) as duplicates, each with its journal
    entry and audit record; with `send`, the source incident gets a comment and is closed too (sources that accept
    it). Returns the closed alarms."""
    originals = [alarm.id]
    if with_case and alarm.case_id is not None:
        originals += list((await db.scalars(select(Alarm.id).where(Alarm.case_id == alarm.case_id,
                                                                   Alarm.duplicate_of.is_(None)))).all())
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
                             labels=("Duplicate",), created_label=label, close=f"Duplicate of {of}")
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


__all__ = ["detect", "mark", "close_for", "joinable", "detection", "MAX_FANOUT", "WINDOW"]
