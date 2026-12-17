"""Cases as attack chains. Nexum prepares the candidates by rules (`candidates`): open alarms of the same
organization within the window, not duplicates, sharing an account, a host or a public address with the alarm
(in any of its forms: app.cases.keys), hub values excluded; when more than MAX_CANDIDATES, those sharing more values,
then the closest in time. The investigation agent decides which of them belong to the same threat and the role of
each (`chain` in its verdict); `apply` turns that into a case: a new one led by the investigated alarm, or the case
one of them is already in. Duplicates follow the alarm they repeat.

A case is named after its subjects (accounts first, then hosts): "Alarms correlated on <subjects>". Every change has
its audit record and journal entries, in the caller's transaction.
"""

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import settings as ai_settings
from app.cases.duplicates import alarm_label
from app.cases.keys import full_key, joinable, sharing, short_key
from app.core.logging import emit
from app.domain.alarm_states import OPEN_STATES
from app.models import Alarm, AlarmEntity, Case, JournalEntry
from app.services import audit
from app.services.context import system_actor

SUBJECT_ORDER = {"account": 0, "user": 0, "mailbox": 0, "host": 1, "device": 1}
MAX_CANDIDATES = 15
RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}


def case_label(case: Case) -> str:
    return f"CASE-{case.number}"


def case_title(subjects: list[str]) -> str:
    """The English form of the name (logs, audit, source comments); the UI builds its own from `subjects`."""
    if not subjects:
        return "Correlated alarms"
    names = subjects[:2]
    more = len(subjects) - len(names)
    text = " and ".join(names) if not more else f"{names[0]}, {names[1]} and {more} more"
    return f"Alarms correlated on {text}"[:500]


def _subject(type_: str, value: str) -> str:
    value = value.strip()
    if type_ in ("host", "device") and "." in value and not value.replace(".", "").isdigit():
        return value.split(".", 1)[0]
    return value


async def candidates(db: AsyncSession, alarm: Alarm) -> list[dict[str, Any]]:
    """The alarms the investigation may link to this one, in time order, each with a key (C1, C2, ...)."""
    conf = await ai_settings.resolve(db, alarm.tenant_id, alarm.organization_id)
    rules = conf.values["correlation"]
    if not rules["enabled"] or not rules["chains"]:
        return []
    entities = [(e.type, e.value) for e in (await db.scalars(
        select(AlarmEntity).where(AlarmEntity.alarm_id == alarm.id))).all()]
    window = timedelta(hours=rules["window_hours"])
    shared = await sharing(db, entities, Alarm.organization_id == alarm.organization_id, Alarm.id != alarm.id,
                           Alarm.state.in_(OPEN_STATES), Alarm.duplicate_of.is_(None),
                           Alarm.created_at >= alarm.created_at - window, Alarm.created_at <= alarm.created_at + window)
    if not shared:
        return []
    others = (await db.scalars(select(Alarm).where(Alarm.id.in_(list(shared))))).all()
    at = alarm.first_event_at or alarm.created_at

    def when(a: Alarm):
        return a.first_event_at or a.created_at

    # More values in common first, then the closest in time; shown in time order.
    best = sorted(others, key=lambda a: (-len(shared[a.id]), abs((when(a) - at).total_seconds()), str(a.id)))
    found = sorted(best[:MAX_CANDIDATES], key=lambda a: (when(a), str(a.id)))
    cases = {c.id: case_label(c) for c in (await db.scalars(
        select(Case).where(Case.id.in_({a.case_id for a in found if a.case_id})))).all()}
    return [{"key": f"C{n}", "alarm_id": str(a.id), "ref": a.external_ref, "title": a.title[:300], "rule": a.rule_name,
             "severity": a.severity, "first_event_at": when(a).isoformat(),
             "mitre_tactics": a.mitre_tactics, "shared": shared[a.id][:6], "case": cases.get(a.case_id)}
            for n, a in enumerate(found, 1)]


async def apply(db: AsyncSession, alarm_id: uuid.UUID, verdict: dict[str, Any]) -> Case | None:
    """Turn the verdict's chain into a case (in the caller's transaction). None when the chain links no alarm."""
    chain = verdict.get("chain") or {}
    links = [x for x in chain.get("alarms") or [] if x.get("alarm_id")]
    if not links:
        return None
    ids = [uuid.UUID(x["alarm_id"]) for x in links]
    # Locked in id order (this alarm with them): two investigations ending together never form two cases for the
    # same alarms, nor move an alarm between cases. Read again under the lock: the case and the state may have
    # changed since the candidates were prepared (an alarm closed, merged, joined to a case meanwhile).
    locked = {a.id: a for a in (await db.scalars(
        select(Alarm).where(Alarm.id.in_([alarm_id, *ids])).order_by(Alarm.id).with_for_update()
        .execution_options(populate_existing=True))).all()}
    alarm = locked.get(alarm_id)
    if alarm is None or alarm.duplicate_of is not None:
        return None
    members = {i: a for i, a in locked.items() if i != alarm_id and a.organization_id == alarm.organization_id
               and a.tenant_id == alarm.tenant_id and a.duplicate_of is None and a.state in OPEN_STATES}
    if not members:
        return None
    roles = {uuid.UUID(x["alarm_id"]): x.get("role") for x in links}
    roles[alarm.id] = chain.get("role")
    case = await db.get(Case, alarm.case_id) if alarm.case_id else None
    if case is None:
        joined = next((a.case_id for a in members.values() if a.case_id), None)
        case = await db.get(Case, joined) if joined else None
    if case is None:
        case = Case(tenant_id=alarm.tenant_id, organization_id=alarm.organization_id, lead_alarm_id=alarm.id,
                    title="Correlated alarms", subjects=[], reason="chain", severity=alarm.severity, alarm_count=0)
        db.add(case)
        await db.flush()
        await audit.record(db, system_actor(), "case.created", tenant_id=alarm.tenant_id, target_type="case",
                           target_id=case.id, target_label=case_label(case),
                           changes={"lead_alarm_id": str(alarm.id), "alarms": [str(i) for i in [alarm.id, *members]]})
        emit("case.created", case_id=str(case.id), alarm_id=str(alarm.id), alarms=len(members) + 1)
    for a in [alarm, *members.values()]:
        role = (str(roles.get(a.id) or "")[:500]) or None
        if a.case_id == case.id:
            if role and not a.case_role:
                await db.execute(update(Alarm).where(Alarm.id == a.id).values(case_role=role))
            continue
        if a.case_id is not None:
            continue  # in another case: an analyst merges cases, the agent never moves alarms between them
        await _join(db, case, a, role, alarm)
    await refresh(db, case)
    return case


async def _join(db: AsyncSession, case: Case, alarm: Alarm, role: str | None, by: Alarm) -> None:
    res = await db.execute(update(Alarm).where(Alarm.id == alarm.id, Alarm.case_id.is_(None))
                           .values(case_id=case.id, case_role=role, version=Alarm.version + 1))
    if res.rowcount != 1:
        return  # joined another case meanwhile: an analyst merges cases
    dups = list((await db.scalars(select(Alarm).where(Alarm.duplicate_of == alarm.id, Alarm.case_id.is_(None),
                                                      Alarm.state.in_(OPEN_STATES)))).all())
    if dups:
        await db.execute(update(Alarm).where(Alarm.id.in_([d.id for d in dups])).values(case_id=case.id))
    for a in [alarm, *dups]:
        db.add(JournalEntry(tenant_id=a.tenant_id, alarm_id=a.id, author_label="Nexum", type="enrichment",
                            body=f"Added to case {case_label(case)} (investigation of {alarm_label(by)}).",
                            details={"event": "case_joined", "case_id": str(case.id), "case": case_label(case),
                                     "reason": "chain", "with": alarm_label(by)}))
    await audit.record(db, system_actor(), "case.alarm.added", tenant_id=case.tenant_id, target_type="case",
                       target_id=case.id, target_label=case_label(case),
                       changes={"alarm_id": str(alarm.id), "reason": "chain", "duplicates": [str(d.id) for d in dups],
                                "by": str(by.id)})
    emit("case.alarm.added", case_id=str(case.id), alarm_id=str(alarm.id), reason="chain", duplicates=len(dups))


async def subjects_of(db: AsyncSession, alarm_ids: list[uuid.UUID]) -> list[str]:
    """Accounts, then hosts, seen in more alarms first; at most 10. The forms of one account or host count as one
    subject (app.cases.keys), named by its UPN for an account, by its short name for a host."""
    if not alarm_ids:
        return []
    count: dict[tuple[int, str], set[uuid.UUID]] = {}
    shown: dict[tuple[int, str], str] = {}
    for e in (await db.scalars(select(AlarmEntity).where(
            AlarmEntity.alarm_id.in_(alarm_ids), AlarmEntity.type.in_(list(SUBJECT_ORDER)))
            .order_by(AlarmEntity.value))).all():
        if not joinable(e.type, e.value):
            continue
        key = (SUBJECT_ORDER[e.type], short_key(e.type, e.value) or full_key(e.type, e.value))
        count.setdefault(key, set()).add(e.alarm_id)
        name = _subject(e.type, e.value)
        if key not in shown or ("@" in name and "@" not in shown[key]):
            shown[key] = name
    ordered = sorted(count.items(), key=lambda kv: (kv[0][0], -len(kv[1]), shown[kv[0]].lower()))
    return [shown[k] for k, _ in ordered][:10]


async def refresh(db: AsyncSession, case: Case) -> None:
    """Count, highest severity, subjects and name of a case from its alarms (duplicates excluded)."""
    rows = list((await db.scalars(select(Alarm).where(Alarm.case_id == case.id, Alarm.duplicate_of.is_(None))
                                  .order_by(Alarm.created_at))).all())
    if not rows:
        return
    subjects = await subjects_of(db, [a.id for a in rows])
    await db.execute(update(Case).where(Case.id == case.id).values(
        alarm_count=len(rows), severity=max((a.severity for a in rows), key=lambda s: RANK.get(s, 0)),
        subjects=subjects, title=case_title(subjects), updated_at=func.now(), version=Case.version + 1))
    await db.refresh(case)


def tactics(alarms: list[Alarm]) -> list[str]:
    """MITRE tactics of the alarms in the order they first appear in time."""
    out: list[str] = []
    for a in sorted(alarms, key=lambda x: x.first_event_at or x.created_at):
        for t in a.mitre_tactics or []:
            if t not in out:
                out.append(t)
    return out


__all__ = ["candidates", "apply", "refresh", "case_label", "case_title", "tactics", "subjects_of"]
