"""Who is in a case, and how an alarm gets in or out: shared by the grouping at arrival (app.cases.grouping), the
investigation's chain (app.cases.chains) and the analyst (app.cases.service).

An alarm joins a case with a status: `to_verify` (grouped at arrival, or linked by an investigation) or `confirmed`
(approved by the analyst, or added by hand). It joins only if it is in no case (a conditional update: two writers
never move an alarm between cases), takes the case's owner when the case has one, and brings its open duplicates.
An alarm taken out of a case gets an exclusion: it never rejoins that case automatically.

A case has the name an analyst gave it, or is named after its subjects (accounts first, then hosts): "Alarms
correlated on <subjects>". Every change has
its audit record and journal entries, in the caller's transaction.
"""

import uuid

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import standing
from app.cases.keys import full_key, joinable, short_key
from app.cases.timing import event_at, last_event_at
from app.domain.alarm_states import OPEN_STATES, state_after_take
from app.models import Alarm, AlarmEntity, Case, CaseExclusion, CaseMergeProposal, JournalEntry, User
from app.services import audit
from app.services.context import Actor, system_actor

SUBJECT_ORDER = {"account": 0, "user": 0, "mailbox": 0, "host": 1, "device": 1}
RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}


def case_label(case: Case) -> str:
    return f"CASE-{case.number}"


def alarm_label(alarm: Alarm) -> str:
    return alarm.external_ref or str(alarm.id)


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


async def members(db: AsyncSession, case_id: uuid.UUID) -> list[Alarm]:
    """The case's alarms, duplicates excluded, in event time order."""
    rows = (await db.scalars(select(Alarm).where(Alarm.case_id == case_id, Alarm.duplicate_of.is_(None)))).all()
    return sorted(rows, key=lambda a: (event_at(a), str(a.id)))


async def is_open(db: AsyncSession, case_id: uuid.UUID) -> bool:
    return bool(await db.scalar(select(func.count(Alarm.id)).where(Alarm.case_id == case_id,
                                                                    Alarm.state.in_(OPEN_STATES))))


async def excluded_cases(db: AsyncSession, alarm_id: uuid.UUID) -> set[uuid.UUID]:
    return set((await db.scalars(select(CaseExclusion.case_id).where(CaseExclusion.alarm_id == alarm_id))).all())


async def new_case(db: AsyncSession, lead: Alarm, *, reason: str, status: str = "to_verify",
                   continues: Case | None = None, name: str | None = None, actor: Actor | None = None) -> Case:
    """An empty case led by `lead` (the alarm whose investigation is the case's); its alarms join it next."""
    case = Case(tenant_id=lead.tenant_id, organization_id=lead.organization_id, lead_alarm_id=lead.id,
                name=name, title=name or "Correlated alarms", subjects=[], reason=reason, status=status,
                severity=lead.severity,
                alarm_count=0, continues_case_id=continues.id if continues else None)
    db.add(case)
    await db.flush()
    await db.refresh(case)
    await audit.record(db, actor or system_actor(), "case.created", tenant_id=lead.tenant_id, target_type="case",
                       target_id=case.id, target_label=case_label(case),
                       changes={"lead_alarm_id": str(lead.id), "reason": reason, "status": status,
                                **({"name": name} if name else {}),
                                **({"continues": case_label(continues)} if continues else {})},
                       log_fields={"case_id": str(case.id), "alarm_id": str(lead.id), "reason": reason})
    return case


async def join(db: AsyncSession, case: Case, alarm: Alarm, *, status: str, reason: str, role: str | None = None,
               by: str = "Nexum", actor: Actor | None = None, takes_owner: bool = True) -> bool:
    """Put an alarm in no case into the case, with its open duplicates. False when it joined another case
    meanwhile. The alarm takes the case's owner when the case has one (the previous owner is in its timeline),
    unless not `takes_owner`."""
    lead = await db.get(Alarm, case.lead_alarm_id) if case.lead_alarm_id else None
    owner = lead.owner_id if takes_owner and lead is not None and lead.id != alarm.id else None
    previous = alarm.owner_id  # read before the update: the ORM writes the new values into `alarm`
    values: dict = {"case_id": case.id, "follows_case_id": None,
                    "case_status": status, "case_role": role, "version": Alarm.version + 1}
    if owner is not None and owner != previous:
        values["owner_id"] = owner
        values["owner_active_at"] = func.now()  # the new owner's time starts now, not at the previous owner's last action
        if alarm.state == "new":  # owned: acknowledged, as when an analyst takes it
            values["state"] = state_after_take(alarm.state)
            values["acknowledged_at"] = func.now()
    res = await db.execute(update(Alarm).where(Alarm.id == alarm.id, Alarm.case_id.is_(None)).values(**values))
    if res.rowcount != 1:
        return False
    dups = list((await db.scalars(select(Alarm).where(Alarm.duplicate_of == alarm.id, Alarm.case_id.is_(None),
                                                      Alarm.state.in_(OPEN_STATES)))).all())
    if dups:
        await db.execute(update(Alarm).where(Alarm.id.in_([d.id for d in dups]))
                         .values(case_id=case.id, case_status=status))
    body = {"grouping": f"Grouped into case {case_label(case)} to verify (shares an entity with its alarms).",
            "chain": f"Linked to case {case_label(case)} by the investigation, to verify.",
            "manual": f"Added to case {case_label(case)}.",
            "reopen": f"Grouped into case {case_label(case)} (reopened), to verify."}[reason]
    for a in [alarm, *dups]:
        db.add(JournalEntry(tenant_id=a.tenant_id, alarm_id=a.id, author_label=by, author_id=actor.user_id if actor else None,
                            type="enrichment", body=body,
                            details={"event": "case_joined", "case_id": str(case.id), "case": case_label(case),
                                     "reason": reason, "status": status}))
    if "owner_id" in values:
        names = {u.id: u.display_name for u in (await db.scalars(select(User).where(
            User.id.in_([x for x in (owner, previous) if x])))).all()}
        db.add(JournalEntry(tenant_id=alarm.tenant_id, alarm_id=alarm.id, author_label=by, type="enrichment",
                            body=f"Owner: {names.get(owner, '?')}, the owner of case {case_label(case)}"
                                 + (f" (was {names.get(previous, '?')})." if previous else "."),
                            details={"event": "owner_from_case", "case": case_label(case),
                                     "from": str(previous) if previous else None, "to": str(owner)}))
    await audit.record(db, actor or system_actor(), "case.alarm.added", tenant_id=case.tenant_id, target_type="case",
                       target_id=case.id, target_label=case_label(case),
                       changes={"alarm_id": str(alarm.id), "reason": reason, "status": status,
                                "duplicates": [str(d.id) for d in dups],
                                **({"owner": [str(previous) if previous else None, str(owner)]}
                                   if "owner_id" in values else {})},
                       log_fields={"case_id": str(case.id), "alarm_id": str(alarm.id), "reason": reason, "duplicates": len(dups)})
    return True


async def take_out(db: AsyncSession, case: Case, alarm: Alarm, *, by: str, actor: Actor | None = None,
                   why: str = "analyst") -> None:
    """Take an alarm (and its duplicates in the case) out of the case; it never rejoins it automatically."""
    await db.execute(update(Alarm).where(Alarm.id == alarm.id, Alarm.case_id == case.id)
                     .values(case_id=None, case_role=None, case_status=None, version=Alarm.version + 1))
    await db.execute(update(Alarm).where(Alarm.duplicate_of == alarm.id, Alarm.case_id == case.id)
                     .values(case_id=None, case_status=None))
    await db.execute(insert(CaseExclusion).values(id=uuid.uuid4(), tenant_id=case.tenant_id, case_id=case.id,
                                                  alarm_id=alarm.id, by_label=by[:254])
                     .on_conflict_do_nothing(index_elements=["case_id", "alarm_id"]))
    await standing.release(db, [alarm.id])
    body = (f"Taken out of case {case_label(case)}: the approved verdict does not include it." if why == "verdict"
            else f"Removed from case {case_label(case)}.")
    db.add(JournalEntry(tenant_id=alarm.tenant_id, alarm_id=alarm.id, author_label=by,
                        author_id=actor.user_id if actor else None, type="enrichment", body=body,
                        details={"event": "case_left", "case": case_label(case), "why": why}))
    await audit.record(db, actor or system_actor(), "case.alarm.removed", tenant_id=case.tenant_id,
                       target_type="case", target_id=case.id, target_label=case_label(case),
                       changes={"alarm_id": str(alarm.id), "why": why},
                       log_fields={"case_id": str(case.id), "alarm_id": str(alarm.id), "why": why})


async def relead(db: AsyncSession, case: Case, actor: Actor | None = None) -> Alarm | None:
    """The lead of a case after a change: the one it has while open, else its earliest open alarm, on which the case's
    investigation continues. With no open alarm the lead stays (its verdict is the case's), unless it left the case."""
    rows = await members(db, case.id)
    if not rows:
        return None
    current = next((a for a in rows if a.id == case.lead_alarm_id), None)
    if current is not None and current.state in OPEN_STATES:
        return current
    lead = next((a for a in rows if a.state in OPEN_STATES), current or rows[0])
    if lead.id == case.lead_alarm_id:
        return lead
    await set_lead(db, case, lead, actor)
    if lead.state in OPEN_STATES:
        await standing.release(db, [lead.id])
    return lead


async def set_lead(db: AsyncSession, case: Case, lead: Alarm, actor: Actor | None = None) -> None:
    before = case.lead_alarm_id
    await db.execute(update(Case).where(Case.id == case.id).values(lead_alarm_id=lead.id, version=Case.version + 1))
    await db.refresh(case)
    await audit.record(db, actor or system_actor(), "case.lead.changed", tenant_id=case.tenant_id, target_type="case",
                       target_id=case.id, target_label=case_label(case),
                       changes={"lead_alarm_id": [str(before) if before else None, str(lead.id)]})


async def take_over(db: AsyncSession, case: Case, before: Alarm, lead: Alarm) -> None:
    """The lead changed on its own: whoever is in charge of the case stays so, and the case stays where it was. Its owner
    and state are its lead's."""
    before = await db.scalar(select(Alarm).where(Alarm.id == before.id).execution_options(populate_existing=True))
    if before is None or before.owner_id is None or before.state not in OPEN_STATES or lead.owner_id == before.owner_id:
        return
    values: dict = {"owner_id": before.owner_id, "owner_active_at": before.owner_active_at, "version": Alarm.version + 1}
    if lead.state == "new":
        values |= {"state": before.state, "acknowledged_at": before.acknowledged_at or func.now()}
    previous = lead.owner_id
    done = await db.execute(update(Alarm).where(Alarm.id == lead.id, Alarm.state.in_(OPEN_STATES)).values(**values))
    if done.rowcount != 1:
        return
    names = {u.id: u.display_name for u in (await db.scalars(select(User).where(
        User.id.in_([x for x in (before.owner_id, previous) if x])))).all()}
    db.add(JournalEntry(tenant_id=lead.tenant_id, alarm_id=lead.id, author_label="Nexum", type="enrichment",
                        body=f"Owner: {names.get(before.owner_id, '?')}, the owner of case {case_label(case)}"
                             + (f" (was {names.get(previous, '?')})." if previous else "."),
                        details={"event": "owner_from_case", "case": case_label(case),
                                 "from": str(previous) if previous else None, "to": str(before.owner_id)}))


async def propose_merge(db: AsyncSession, case: Case, other: Case, alarm: Alarm | None) -> bool:
    """Propose merging `other` into `case` (once per pair while open). Never merges."""
    if case.id == other.id or case.organization_id != other.organization_id:
        return False
    exists = await db.scalar(select(CaseMergeProposal.id).where(
        CaseMergeProposal.status == "open",
        ((CaseMergeProposal.case_id == case.id) & (CaseMergeProposal.other_case_id == other.id))
        | ((CaseMergeProposal.case_id == other.id) & (CaseMergeProposal.other_case_id == case.id))))
    if exists:
        return False
    db.add(CaseMergeProposal(tenant_id=case.tenant_id, case_id=case.id, other_case_id=other.id,
                             alarm_id=alarm.id if alarm else None, status="open"))
    await db.flush()
    await audit.record(db, system_actor(), "case.merge.proposed", tenant_id=case.tenant_id, target_type="case",
                       target_id=case.id, target_label=case_label(case),
                       changes={"other": case_label(other), "alarm_id": str(alarm.id) if alarm else None},
                       log_fields={"case_id": str(case.id), "other_case_id": str(other.id)})
    return True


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
    """Count, highest severity, event window, subjects and name of a case from its alarms (duplicates excluded)."""
    rows = await members(db, case.id)
    if not rows:
        return
    subjects = await subjects_of(db, [a.id for a in rows])
    await db.execute(update(Case).where(Case.id == case.id).values(
        alarm_count=len(rows), severity=max((a.severity for a in rows), key=lambda s: RANK.get(s, 0)),
        first_event_at=min(event_at(a) for a in rows), last_event_at=max(last_event_at(a) for a in rows),
        subjects=subjects, title=case.name or case_title(subjects), updated_at=func.now(), version=Case.version + 1))
    await db.refresh(case)


def tactics(alarms: list[Alarm]) -> list[str]:
    """MITRE tactics of the alarms in the order they first appear in time."""
    out: list[str] = []
    for a in sorted(alarms, key=lambda x: event_at(x)):
        for t in a.mitre_tactics or []:
            if t not in out:
                out.append(t)
    return out


__all__ = ["case_label", "alarm_label", "case_title", "members", "is_open", "excluded_cases", "new_case", "join",
           "take_out", "relead", "set_lead", "take_over", "propose_merge", "subjects_of", "refresh", "tactics"]
