"""Correlation at ingestion: a new alarm that shares an entity with an open alarm of the same organization, within
the organization's window, joins that alarm's case (or forms one with it).

- duplicate: the same detection (rule, or title when the source has no rule) on a shared entity;
- chain: a different detection sharing an account or a host (when the setting `chains` is on).

Generic values never join alarms: private, loopback and link-local IP addresses, values shorter than 3
characters, and values shared by more than MAX_FANOUT open alarms in the window (gateways, scanners). Every
case change has its audit record and a journal entry on the alarm, in the ingestion transaction.
"""

import ipaddress
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import settings as ai_settings
from app.core.logging import emit
from app.domain.alarm_states import OPEN_STATES
from app.models import Alarm, AlarmEntity, Case, Connector, JournalEntry
from app.services import audit
from app.services.context import system_actor

CHAIN_TYPES = ("account", "user", "host", "device", "mailbox")
# A value seen in more open alarms than this within the window (a VPN gateway, a scanner, a shared mailbox) says
# nothing about one story: it never joins alarms.
MAX_FANOUT = 15
RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}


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


def case_label(case: Case) -> str:
    return f"C-{case.number}"


async def correlate(db: AsyncSession, connector: Connector, alarm_ids: list[uuid.UUID]) -> int:
    """Correlate newly imported alarms (in the caller's transaction). Returns how many joined a case."""
    if not alarm_ids:
        return 0
    conf = await ai_settings.resolve(db, connector.tenant_id, connector.organization_id)
    rules = conf.values["correlation"]
    if not rules["enabled"]:
        return 0
    joined = 0
    for alarm_id in alarm_ids:
        alarm = await db.get(Alarm, alarm_id)
        if alarm is None or alarm.case_id is not None:
            continue
        match = await _best_match(db, alarm, rules)
        if match is None:
            continue
        other, reason, shared = match
        await _join(db, alarm, other, reason, shared)
        joined += 1
    return joined


async def _best_match(db: AsyncSession, alarm: Alarm, rules: dict[str, Any]) -> tuple[Alarm, str, str] | None:
    mine = [(e.type, e.value) for e in (await db.scalars(select(AlarmEntity).where(AlarmEntity.alarm_id == alarm.id))).all()
            if joinable(e.type, e.value)]
    if not mine:
        return None
    values = {v.lower(): (t, v) for t, v in mine}
    since = alarm.created_at - timedelta(hours=rules["window_hours"])
    rows = (await db.execute(
        select(Alarm, AlarmEntity.type, AlarmEntity.value)
        .join(AlarmEntity, AlarmEntity.alarm_id == Alarm.id)
        .where(Alarm.organization_id == alarm.organization_id, Alarm.id != alarm.id, Alarm.state.in_(OPEN_STATES),
               Alarm.created_at >= since, func.lower(AlarmEntity.value).in_(list(values)))
        .order_by(Alarm.created_at.desc()).limit(200))).all()
    fanout: dict[str, set[uuid.UUID]] = {}
    for other, _, value in rows:
        fanout.setdefault(value.lower(), set()).add(other.id)
    best: tuple[int, Alarm, str, str] | None = None
    for other, type_, value in rows:
        if not joinable(type_, value) or len(fanout[value.lower()]) > MAX_FANOUT:
            continue
        if detection(other) == detection(alarm):
            score, reason = 2, "duplicate"
        elif rules["chains"] and type_ in CHAIN_TYPES:
            score, reason = 1, "chain"
        else:
            continue
        if best is None or score > best[0]:
            best = (score, other, reason, value)
    return None if best is None else (best[1], best[2], best[3])


async def _join(db: AsyncSession, alarm: Alarm, other: Alarm, reason: str, shared: str) -> None:
    case = await db.get(Case, other.case_id) if other.case_id else None
    created = case is None
    if case is None:
        case = Case(tenant_id=alarm.tenant_id, organization_id=alarm.organization_id, title=other.title[:500],
                    reason=reason, shared=shared[:300], severity=other.severity, alarm_count=1)
        db.add(case)
        await db.flush()
        await db.execute(update(Alarm).where(Alarm.id == other.id).values(case_id=case.id))
        await audit.record(db, system_actor(), "case.created", tenant_id=alarm.tenant_id, target_type="case",
                           target_id=case.id, target_label=case_label(case),
                           changes={"reason": reason, "shared": shared[:300], "alarms": [str(other.id), str(alarm.id)]})
    elif case.reason == "duplicate" and reason == "chain":
        case.reason = "chain"
    await db.execute(update(Alarm).where(Alarm.id == alarm.id).values(case_id=case.id))
    await refresh(db, case)
    db.add(JournalEntry(tenant_id=alarm.tenant_id, alarm_id=alarm.id, author_label="Nexum", type="enrichment",
                        body=f"Added to case {case_label(case)} ({reason}: {shared[:200]}).",
                        details={"event": "case_joined", "case_id": str(case.id), "case": case_label(case),
                                 "reason": reason, "shared": shared[:200], "with": other.external_ref or str(other.id)}))
    await audit.record(db, system_actor(), "case.alarm.added", tenant_id=alarm.tenant_id, target_type="case",
                       target_id=case.id, target_label=case_label(case),
                       changes={"alarm_id": str(alarm.id), "reason": reason, "shared": shared[:300], "created": created})
    emit("case.alarm.added", case_id=str(case.id), alarm_id=str(alarm.id), reason=reason, created=created)


async def refresh(db: AsyncSession, case: Case) -> None:
    """Count, highest severity and title of a case from its alarms."""
    rows = (await db.execute(select(Alarm.severity, Alarm.title, Alarm.rule_name).where(Alarm.case_id == case.id)
                             .order_by(Alarm.created_at))).all()
    if not rows:
        return
    rules = list(dict.fromkeys((r.rule_name or r.title) for r in rows))
    more = " …" if len(rules) > 3 else ""
    title = rules[0] if len(rules) == 1 else f"{case.shared or rules[0]}: {', '.join(rules[:3])}{more}"
    await db.execute(update(Case).where(Case.id == case.id).values(
        alarm_count=len(rows), severity=max((r.severity for r in rows), key=lambda s: RANK.get(s, 0)), title=title[:500],
        reason=case.reason, updated_at=func.now(), version=Case.version + 1))
    await db.refresh(case)


__all__ = ["correlate", "refresh", "case_label"]
