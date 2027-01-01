"""The investigation's side of cases (docs/DESIGN.md, *Cases: grouped at arrival, confirmed by the analyst*).

- `candidates`: what the investigation is asked to assess. First the alarms of its case still to verify, then other
  open alarms of the same organization near in event time that share an account, a host or a public address with it
  (any of their forms: app.cases.keys), hubs and alarms taken out of the case excluded; those sharing more values,
  then the closest in time; given in time order, each with a key (ALARM-1, ALARM-2, ...).
- `propose`, when the investigation ends: its chain is a proposal. The linked alarms join the investigated alarm's
  case as to verify (a new case that begins with it when it has none); a linked alarm in another case gives a merge proposal.
- `confirm`, when the analyst (or the approval policy) approves the case's verdict: the case is confirmed; each alarm
  to verify that the verdict links is confirmed, each one it assessed and left out is taken out of the case (and
  never rejoins it automatically); alarms that joined after the investigation started stay to verify.
"""

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import settings as ai_settings
from app.cases import assessed as already
from app.cases import charge
from app.cases.keys import sharing
from app.cases.locks import alarms_in, cases_of, lock_alarms, lock_cases, lock_series
from app.cases.membership import (
    alarm_label,
    case_label,
    case_title,
    excluded_cases,
    followed,
    is_open,
    join,
    members,
    new_case,
    propose_merge,
    refresh,
    size,
    subjects_of,
    tactics,
    take_out,
)
from app.cases.timing import EVENT_AT, event_at
from app.domain.alarm_states import OPEN_STATES
from app.guardrails import events as guardrail_events
from app.models import Alarm, AlarmEntity, Case, CaseExclusion
from app.services import audit
from app.services.context import Actor, system_actor
from app.services.timespan import position

KEY = "ALARM-"  # never "C2" and the like, which means command and control in a report
MAX_CANDIDATES = 15  # the default of `max_candidates`


async def candidates(db: AsyncSession, alarm: Alarm, only: set[str] | None = None) -> list[dict[str, Any]]:
    """The alarms the investigation assesses with this one, in time order, each with a key (ALARM-1, ALARM-2, ...).
    `only`: of an analysis made for a case (app.cases.analyses), the alarms of its group and no others. Where the
    organization does not group its alarms, those of the case alone: no other could join it."""
    conf = await ai_settings.resolve(db, alarm.tenant_id, alarm.organization_id)
    rules = conf.values["correlation"]
    grouped = rules["enabled"] and rules["grouping"]
    if alarm.case_id is None and not grouped:
        return []
    limit = rules["max_candidates"]
    pending: list[Alarm] = []
    if alarm.case_id is not None:
        # Of an analysis, also those an analyst put in the case: that they are of its group is Nexum's guess.
        pending = [a for a in await members(db, alarm.case_id) if a.id != alarm.id and (
            a.case_status == "to_verify" if only is None else a.state in OPEN_STATES)]
        # Those not assessed yet first: a case with more than the limit is assessed a part at a time.
        case = await db.get(Case, alarm.case_id)
        done = await already.seen(db, case) if case is not None else set()
        pending.sort(key=lambda a: str(a.id) in done)
    entities = [(e.type, e.value) for e in (await db.scalars(
        select(AlarmEntity).where(AlarmEntity.alarm_id == alarm.id))).all()]
    window = timedelta(hours=rules["idle_hours"])
    at = event_at(alarm)
    where = [Alarm.organization_id == alarm.organization_id, Alarm.id != alarm.id, Alarm.state.in_(OPEN_STATES),
             Alarm.duplicate_of.is_(None), EVENT_AT >= at - window, EVENT_AT <= at + window]
    if alarm.case_id is not None:
        where += [(Alarm.case_id.is_(None)) | (Alarm.case_id != alarm.case_id),
                  ~Alarm.id.in_(select(CaseExclusion.alarm_id).where(CaseExclusion.case_id == alarm.case_id))]
    shared = await sharing(db, entities, *where, hub=rules["hub_threshold"]) if grouped else {}
    others = list((await db.scalars(select(Alarm).where(Alarm.id.in_(list(shared))))).all()) if shared else []
    # More values in common first, then the closest in time.
    others.sort(key=lambda a: (-len(shared[a.id]), abs((event_at(a) - at).total_seconds()), str(a.id)))
    chosen = pending[:limit] + others[:max(0, limit - len(pending))] if only is None \
        else [a for a in pending if str(a.id) in only][:limit]
    found = sorted(chosen, key=lambda a: (event_at(a), str(a.id)))
    cases = {c.id: case_label(c) for c in (await db.scalars(
        select(Case).where(Case.id.in_({a.case_id for a in found if a.case_id})))).all()} if found else {}
    return [{"key": f"{KEY}{n}", "alarm_id": str(a.id), "ref": a.external_ref, "title": a.title[:300], "rule": a.rule_name,
             "severity": a.severity, "first_event_at": event_at(a).isoformat(),
             "from_this_alarm": position(event_at(a), at), "mitre_tactics": a.mitre_tactics,
             "shared": shared.get(a.id, [])[:6], "case": cases.get(a.case_id),
             "in_this_case": a.case_id is not None and a.case_id == alarm.case_id}
            for n, a in enumerate(found, 1)]


async def propose(db: AsyncSession, alarm_id: uuid.UUID, verdict: dict[str, Any]) -> Case | None:
    """The verdict's chain as a proposal (in the caller's transaction): the linked alarms join the case to verify.
    One whose link has no proof joins a case there is, for the analyst to decide: it never makes one, nor proposes a
    merge. None when the chain links no alarm."""
    chain = verdict.get("chain") or {}
    links = [x for x in chain.get("alarms") or [] if x.get("alarm_id")]
    unproven = {uuid.UUID(x["alarm_id"]) for x in chain.get("unproven") or []}
    ids = [*(uuid.UUID(x["alarm_id"]) for x in links), *unproven]
    if not ids:
        return None
    # Cases first, then the alarms (app/cases/locks.py); an alarm that moved to an unlocked case meanwhile waits.
    held = await lock_cases(db, await cases_of(db, [alarm_id, *ids]))
    locked = {i: a for i, a in (await lock_alarms(db, [alarm_id, *ids, *await alarms_in(db, held)])).items()
              if a.case_id is None or a.case_id in held}
    alarm = locked.get(alarm_id)
    if alarm is None or alarm.duplicate_of is not None:
        return None
    conf = await ai_settings.resolve(db, alarm.tenant_id, alarm.organization_id)
    cap = conf.values["correlation"]["max_alarms"]
    linked = {i: a for i, a in locked.items() if i in ids and i != alarm_id and a.organization_id == alarm.organization_id
              and a.tenant_id == alarm.tenant_id and a.duplicate_of is None and a.state in OPEN_STATES}
    if not linked:
        return None
    roles = {uuid.UUID(x["alarm_id"]): (str(x.get("role") or "")[:500] or None) for x in links}
    case = await db.get(Case, alarm.case_id) if alarm.case_id else None
    if case is None:
        # A new case only when at least one linked alarm can join it: never a case of one alarm.
        joinable = [a for a in linked.values() if a.case_id is None and a.id not in unproven]
        if not joinable:
            return None  # all in other cases: nothing to form here (merging is the analyst's)
        case = await new_case(db, alarm, reason="chain", continues=await followed(db, [alarm, *joinable]))
        await join(db, case, alarm, status="to_verify", reason="chain", role=str(chain.get("role") or "")[:500] or None)
    elif chain.get("role") and not alarm.case_role:
        await db.execute(update(Alarm).where(Alarm.id == alarm.id).values(case_role=str(chain["role"])[:500]))
    count = await size(db, case.id)
    excluded = set((await db.scalars(select(CaseExclusion.alarm_id).where(CaseExclusion.case_id == case.id))).all())
    for a in linked.values():
        if a.case_id == case.id:
            if roles.get(a.id) and not a.case_role:
                await db.execute(update(Alarm).where(Alarm.id == a.id).values(case_role=roles[a.id]))
            continue
        if a.case_id is not None:
            other = await db.get(Case, a.case_id)
            if other is not None and a.id not in unproven:
                await propose_merge(db, case, other, a)
            continue  # in another case: merging is the analyst's
        if a.id in excluded:
            continue
        if count >= cap:
            guardrail_events.record(db, "max_alarms", tenant_id=a.tenant_id, organization_id=a.organization_id,
                                    alarm_id=a.id, detail=case_label(case))
            continue
        if await join(db, case, a, status="to_verify", reason="chain", role=roles.get(a.id)):
            count += 1
    await refresh(db, case)
    return case


async def confirm(db: AsyncSession, alarm: Alarm, case_id: uuid.UUID | None, verdict: dict[str, Any], label: str,
                  actor: Actor | None = None, chosen: list[uuid.UUID] | None = None,
                  dropped: list[uuid.UUID] | None = None) -> list[Alarm]:
    """At the approval of the verdict of the case `case_id`, about `alarm`: the case is confirmed and each alarm to verify
    decided. The analyst's explicit choices win (`chosen`: confirm, `dropped`: take out); otherwise as the verdict says:
    linked, confirmed; assessed and left out, taken out; not assessed (arrived after the run), still to verify. An alarm the
    analyst did not see (the page was older than the verdict) follows the verdict. Returns the alarms newly confirmed,
    `alarm` aside. A decided case stays, even with one alarm left: it is the record of the decision. No case: the verdict
    is about the alarm alone."""
    if case_id is None:
        await lock_series(db, [alarm.id])  # those that repeat it are closed by the approval
        return []
    case = await db.scalar(select(Case).where(Case.id == case_id).with_for_update(key_share=True))
    await lock_series(db, [alarm.id, *await alarms_in(db, [case_id])])
    if case is None:
        return []
    chain = verdict.get("chain") or {}
    linked = {str(x.get("alarm_id")) for x in chain.get("alarms") or []}
    assessed = already.decided(chain)
    yes = {str(x) for x in chosen or []}
    no = {str(x) for x in dropped or []} - yes
    conf = await ai_settings.resolve(db, alarm.tenant_id, alarm.organization_id)
    drop_left_out = conf.values["guardrails"]["case_left_out"]
    from app.cases import left_out  # builds on the case's runs, which build on this module's
    attacks = await left_out.attacks(db, case)
    confirmed: list[Alarm] = []
    left: list[Alarm] = []
    for a in await members(db, case.id):
        if a.id == alarm.id or a.case_status != "to_verify":
            continue
        key = str(a.id)
        if key in yes or (key not in no and key in linked):
            await db.execute(update(Alarm).where(Alarm.id == a.id).values(case_status="confirmed",
                                                                          version=Alarm.version + 1))
            await db.execute(update(Alarm).where(Alarm.duplicate_of == a.id, Alarm.case_id == case.id)
                             .values(case_status="confirmed"))
            confirmed.append(a)
        elif key in no or (drop_left_out and key in assessed):  # left out; one that arrived after the run stays to verify
            if key not in no:
                guardrail_events.record(db, "case_left_out", tenant_id=a.tenant_id, organization_id=a.organization_id,
                                        alarm_id=a.id, detail=case_label(case))
            await take_out(db, case, a, by=label, actor=actor, why="verdict")
            if a.id in attacks and a.state in OPEN_STATES:
                left.append(a)
    await left_out.regroup(db, case, left, actor)
    await db.execute(update(Alarm).where(Alarm.id == alarm.id).values(case_status="confirmed"))
    await db.execute(update(Alarm).where(Alarm.duplicate_of == alarm.id, Alarm.case_id == case.id)
                     .values(case_status="confirmed"))
    was = case.status
    await db.execute(update(Case).where(Case.id == case.id).values(status="confirmed"))
    await charge.align(db, case, actor=actor)
    await refresh(db, case)
    await audit.record(db, actor or system_actor(), "case.confirmed", tenant_id=case.tenant_id, target_type="case",
                       target_id=case.id, target_label=case_label(case),
                       changes={"status": [was, "confirmed"], "confirmed": [str(a.id) for a in confirmed],
                                "by": label},
                       log_fields={"case_id": str(case.id), "confirmed": len(confirmed)})
    return confirmed




__all__ = ["candidates", "propose", "confirm", "refresh", "case_label", "case_title", "tactics", "subjects_of",
           "alarm_label", "is_open", "excluded_cases", "MAX_CANDIDATES"]
