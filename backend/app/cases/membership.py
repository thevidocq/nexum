"""Who is in a case, and how an alarm gets in or out: shared by the grouping at arrival (app.cases.grouping), the
investigation's chain (app.cases.chains) and the analyst (app.cases.service).

An alarm joins a case with a status: `to_verify` (grouped at arrival, or linked by an investigation) or `confirmed`
(approved by the analyst, or added by hand). It joins only if it is in no case (a conditional update: two writers
never move an alarm between cases), has the owner and the state of the case from then on (app.cases.charge), and brings
its open duplicates.
An alarm taken out of a case gets an exclusion: it never rejoins that case automatically.

A case has the name an analyst gave it, or is named after its subjects (accounts first, then hosts): "Alarms
correlated on <subjects>". Every change has
its audit record and journal entries, in the caller's transaction.
"""

import uuid
from collections.abc import Collection

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.ai import standing
from app.cases import charge
from app.cases.keys import full_key, joinable, short_key
from app.cases.locks import alarms_in
from app.cases.timing import event_at, last_event_at
from app.domain.alarm_states import OPEN_STATES
from app.models import Alarm, AlarmEntity, Case, CaseExclusion, CaseMergeProposal, JournalEntry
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


async def size(db: AsyncSession, case_id: uuid.UUID) -> int:
    """How many alarms the case has, duplicates excluded."""
    return int(await db.scalar(select(func.count(Alarm.id)).where(Alarm.case_id == case_id, Alarm.duplicate_of.is_(None))) or 0)


async def is_open(db: AsyncSession, case_id: uuid.UUID) -> bool:
    return bool(await db.scalar(select(func.count(Alarm.id)).where(Alarm.case_id == case_id,
                                                                    Alarm.state.in_(OPEN_STATES))))


async def excluded_cases(db: AsyncSession, alarm_id: uuid.UUID) -> set[uuid.UUID]:
    return set((await db.scalars(select(CaseExclusion.case_id).where(CaseExclusion.alarm_id == alarm_id))).all())


async def followed(db: AsyncSession, alarms: list[Alarm]) -> Case | None:
    """The case that a new one of these alarms continues: the one the first of them that was alone followed."""
    case_id = next((a.follows_case_id for a in alarms if a.follows_case_id), None)
    return await db.get(Case, case_id) if case_id else None


async def new_case(db: AsyncSession, main: Alarm, *, reason: str, status: str = "to_verify",
                   continues: Case | None = None, name: str | None = None, actor: Actor | None = None) -> Case:
    """An empty case that begins with `main`; its alarms join it next, `main` first. `continues`: the case it goes on
    from (`followed`)."""
    case = Case(tenant_id=main.tenant_id, organization_id=main.organization_id, main_alarm_id=main.id,
                name=name, title=name or "Correlated alarms", subjects=[], reason=reason, status=status,
                severity=main.severity,
                alarm_count=0, continues_case_id=continues.id if continues else None)
    db.add(case)
    await db.flush()
    await db.refresh(case)
    await audit.record(db, actor or system_actor(), "case.created", tenant_id=main.tenant_id, target_type="case",
                       target_id=case.id, target_label=case_label(case),
                       changes={"main_alarm_id": str(main.id), "reason": reason, "status": status,
                                **({"name": name} if name else {}),
                                **({"continues": case_label(continues)} if continues else {})},
                       log_fields={"case_id": str(case.id), "alarm_id": str(main.id), "reason": reason})
    return case


async def join(db: AsyncSession, case: Case, alarm: Alarm, *, status: str, reason: str, role: str | None = None,
               by: str = "Nexum", actor: Actor | None = None) -> bool:
    """Put an alarm in no case into the case, with its open duplicates. False when it joined another case
    meanwhile. The owner and the state are the case's from then on (app.cases.charge): a case with no owner takes the
    alarm's."""
    values: dict = {"case_id": case.id, "follows_case_id": None,
                    "case_status": status, "case_role": role, "version": Alarm.version + 1}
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
    await audit.record(db, actor or system_actor(), "case.alarm.added", tenant_id=case.tenant_id, target_type="case",
                       target_id=case.id, target_label=case_label(case),
                       changes={"alarm_id": str(alarm.id), "reason": reason, "status": status,
                                "duplicates": [str(d.id) for d in dups]},
                       log_fields={"case_id": str(case.id), "alarm_id": str(alarm.id), "reason": reason, "duplicates": len(dups)})
    await db.refresh(alarm)
    joined = [alarm.id, *(d.id for d in dups)]
    if await standing.adopt(db, case.id, alarm.id):
        await set_main(db, case, alarm)
        await not_given(db, case, set(await alarms_in(db, [case.id])) - set(joined))
    else:
        await standing.hold(db, [alarm.id])
        await not_given(db, case, joined)
    await db.refresh(alarm)
    await charge.align(db, case)
    return True


async def not_given(db: AsyncSession, case: Case, alarm_ids: Collection[uuid.UUID]) -> None:
    """Alarms of a case whose verdict, which waits for a decision or is being made, says nothing of them: they came after it,
    or it came with another alarm. They are to verify, and its approval leaves them open."""
    last = await standing.latest(db, case_id=case.id)
    waits = last is not None and last.status == "succeeded" and last.review_state in ("awaiting", "needs_analyst")
    if not waits and (last is None or last.status != "running"):  # none, or one that failed: there is no verdict
        return
    await db.execute(update(Alarm).where(Alarm.id.in_(alarm_ids), Alarm.case_id == case.id, Alarm.case_status == "confirmed")
                     .values(case_status="to_verify", version=Alarm.version + 1))


async def take_out(db: AsyncSession, case: Case, alarm: Alarm, *, by: str, actor: Actor | None = None,
                   why: str = "analyst") -> bool:
    """Take an alarm (and its duplicates in the case) out of the case; it never rejoins it automatically. True when the
    case is left without its verdict, which was about that alarm."""
    await db.execute(update(Alarm).where(Alarm.id == alarm.id, Alarm.case_id == case.id)
                     .values(case_id=None, case_role=None, case_status=None, version=Alarm.version + 1))
    await db.execute(update(Alarm).where(Alarm.duplicate_of == alarm.id, Alarm.case_id == case.id)
                     .values(case_id=None, case_status=None))
    await db.execute(insert(CaseExclusion).values(id=uuid.uuid4(), tenant_id=case.tenant_id, case_id=case.id,
                                                  alarm_id=alarm.id, by_label=by[:254])
                     .on_conflict_do_nothing(index_elements=["case_id", "alarm_id"]))
    following = await main_alarm(db, case)
    lost = await standing.give_back(db, case.id, alarm.id,
                                    following.id if following is not None and following.state in OPEN_STATES else None)
    await standing.release(db, [alarm.id])
    if case.main_alarm_id == alarm.id:
        await set_main(db, case, following)
    body = (f"Taken out of case {case_label(case)}: the approved verdict does not include it." if why == "verdict"
            else f"Removed from case {case_label(case)}.")
    db.add(JournalEntry(tenant_id=alarm.tenant_id, alarm_id=alarm.id, author_label=by,
                        author_id=actor.user_id if actor else None, type="enrichment", body=body,
                        details={"event": "case_left", "case": case_label(case), "why": why}))
    await audit.record(db, actor or system_actor(), "case.alarm.removed", tenant_id=case.tenant_id,
                       target_type="case", target_id=case.id, target_label=case_label(case),
                       changes={"alarm_id": str(alarm.id), "why": why},
                       log_fields={"case_id": str(case.id), "alarm_id": str(alarm.id), "why": why})
    return lost


async def main_alarm(db: AsyncSession, case: Case) -> Alarm | None:
    """The alarm a new investigation of the case starts from: the one its verdict is about while it is open, else its
    earliest open alarm (none open: the one it has, else the first)."""
    rows = await members(db, case.id)
    current = next((a for a in rows if a.id == case.main_alarm_id), None)
    if current is not None and current.state in OPEN_STATES:
        return current
    return next((a for a in rows if a.state in OPEN_STATES), current or (rows[0] if rows else None))


async def set_main(db: AsyncSession, case: Case, alarm: Alarm | None) -> None:
    """The alarm the case's verdict is about: nothing else of the case depends on it."""
    if alarm is not None and alarm.id != case.main_alarm_id:
        await db.execute(update(Case).where(Case.id == case.id).values(main_alarm_id=alarm.id))
        await db.refresh(case)


def _pair(case: Case, other: Case) -> ColumnElement[bool]:
    return (((CaseMergeProposal.case_id == case.id) & (CaseMergeProposal.other_case_id == other.id))
            | ((CaseMergeProposal.case_id == other.id) & (CaseMergeProposal.other_case_id == case.id)))


async def propose_merge(db: AsyncSession, case: Case, other: Case, alarm: Alarm | None) -> bool:
    """Propose merging `other` into `case` (once per pair while open). Never merges."""
    if case.id == other.id or case.organization_id != other.organization_id:
        return False
    exists = await db.scalar(select(CaseMergeProposal.id).where(
        CaseMergeProposal.status == "open", _pair(case, other)))
    if exists:
        return False
    # Dismissed by an analyst: proposed again only for an alarm that they had not seen then.
    dismissed = await db.scalar(select(func.max(CaseMergeProposal.updated_at)).where(
        CaseMergeProposal.status == "dismissed", _pair(case, other)))
    if dismissed is not None and (alarm is None or alarm.created_at <= dismissed):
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


__all__ = ["case_label", "alarm_label", "case_title", "members", "size", "is_open", "excluded_cases", "followed", "new_case",
           "not_given", "join", "take_out", "main_alarm", "set_main", "propose_merge", "subjects_of", "refresh", "tactics"]
