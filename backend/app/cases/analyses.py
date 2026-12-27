"""The analyses of a case (docs/DESIGN.md, *A case: every alarm investigated*). The verdict of a case comes after the
investigation of each of its alarms, each as full as if the alarm were alone: a run of its own, on that alarm, that
belongs to the case's (`case_run_id`). The case's run waits, queued, until they end; then it moves to the alarm of the most
serious threat found, which leads the case from there on, and gives the one verdict with all of them in hand: the story
from the first alarm, the outcome of the worst.

Alarms of the same threat (the same detection, or a MITRE tactic in common, on the same account or host) are one
analysis: the first of them is investigated and the others are assessed with it. A case of one threat has no analyses:
the case's run is its investigation. An alarm that already has a verdict that was not rejected is not investigated
again, unless the whole case is. At most `case_analyses` start for one run beside the lead's (0: none)."""

import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import runs, standing
from app.ai import settings as ai_settings
from app.cases.keys import IDENTITY, MACHINE, addresses_of, keys, other_origin
from app.cases.membership import alarm_label, case_label, members, set_lead, take_over
from app.cases.timing import event_at
from app.core.db import session_scope
from app.core.logging import emit, emit_error
from app.domain.alarm_states import OPEN_STATES
from app.guardrails import events as guardrail_events
from app.models import AiRun, Alarm, AlarmEntity, Case, InvestigationStep
from app.models.connectors import SEVERITIES
from app.services import audit, history, working
from app.services.context import system_actor

TRIGGER = "case"  # AiRun.trigger of an analysis started for a case
ACTIVE = ("queued", "running")


@dataclass
class Group:
    """Alarms of one threat: the first one is investigated for all."""
    first: Alarm
    others: list[Alarm] = field(default_factory=list)

    @property
    def alarms(self) -> list[Alarm]:
        return [self.first, *self.others]


def _alike(a: Alarm, b: Alarm, accounts: dict[uuid.UUID, set], hosts: dict[uuid.UUID, set],
           addresses: dict[uuid.UUID, set[str]]) -> bool:
    """The same detection on the same account or host, unless from another public address (as app.cases.duplicates); or
    another detection of the same tactic on them, unless it is about another account: two people on one server are
    two stories."""
    mine, theirs = accounts.get(a.id, set()), accounts.get(b.id, set())
    if not (mine & theirs or hosts.get(a.id, set()) & hosts.get(b.id, set())):
        return False
    if a.rule_name and a.rule_name == b.rule_name:
        return not other_origin(addresses.get(a.id, set()), addresses.get(b.id, set()))
    return bool(set(a.mitre_tactics or []) & set(b.mitre_tactics or [])) and not (mine and theirs and not mine & theirs)


async def groups(db: AsyncSession, lead: Alarm) -> list[Group]:
    """The open alarms of the lead's case by threat, in time order: the lead's own group first. The groups are the same
    whichever alarm leads."""
    others = [a for a in await members(db, lead.case_id) if a.id != lead.id and a.state in OPEN_STATES] if lead.case_id else []
    accounts: dict[uuid.UUID, set] = {}
    hosts: dict[uuid.UUID, set] = {}
    for e in (await db.scalars(select(AlarmEntity).where(AlarmEntity.alarm_id.in_([a.id for a in [lead, *others]]),
                                                         AlarmEntity.type.in_((*IDENTITY, *MACHINE))))).all():
        (accounts if e.type in IDENTITY else hosts).setdefault(e.alarm_id, set()).update(keys(e.type, e.value))
    apart = (await ai_settings.resolve(db, lead.tenant_id, lead.organization_id)).values["guardrails"]["duplicate_address"]
    addresses = await addresses_of(db, [a.id for a in [lead, *others]]) if apart and others else {}
    out: list[Group] = []
    for a in sorted([lead, *others], key=lambda x: (event_at(x), str(x.id))):
        # Compared with the one investigated for the group, never with one it was only put beside.
        home = next((g for g in out if _alike(g.first, a, accounts, hosts, addresses)), None)
        if home is not None:
            home.others.append(a)
        else:
            out.append(Group(a))
    return sorted(out, key=lambda g: lead not in g.alarms)  # stable: the rest stay in time order


async def _verdicts(db: AsyncSession, alarms: list[Alarm]) -> dict[uuid.UUID, AiRun]:
    """The verdict that stands of each alarm alone: its latest investigation that ended with one, unless it was rejected.
    The verdicts of a case are not here: they are about more than their alarm."""
    out: dict[uuid.UUID, AiRun] = {}
    for run in (await db.scalars(select(AiRun).where(
            AiRun.alarm_id.in_([a.id for a in alarms]), AiRun.kind == "investigation", AiRun.status == "succeeded",
            AiRun.of_case.is_(False)).order_by(AiRun.created_at.desc()))).all():
        out.setdefault(run.alarm_id, run)
    return {k: r for k, r in out.items() if r.review_state != "rejected" and (r.result or {}).get("verdict")}


def _found(group: Group, known: dict[uuid.UUID, AiRun]) -> Alarm | None:
    """The alarm investigated for the group, once it has a verdict."""
    return next((a for a in group.alarms if a.id in known), None)


def _not_the_same(verdict: dict[str, Any]) -> dict[str, str | None]:
    """The alarms of its group that an investigation found to be something else, with the reason."""
    return {x.get("alarm_id"): x.get("reason") for x in (verdict.get("chain") or {}).get("left_out") or []}


async def outcomes(db: AsyncSession, lead: Alarm) -> dict[uuid.UUID, str | None]:
    """What each alarm of the lead's case was found to be by its own investigation; an alarm like another, by that
    one's, unless it said they are not the same. Those not investigated are not here."""
    out: dict[uuid.UUID, str | None] = {}
    all_ = await groups(db, lead)
    known = await _verdicts(db, [a for g in all_ for a in g.alarms])
    for g in all_:
        of = _found(g, known)
        if of is None:
            continue
        verdict = known[of.id].result["verdict"]
        apart = _not_the_same(verdict)
        for a in g.alarms:
            if a.id in known:
                out[a.id] = known[a.id].result["verdict"].get("outcome")
            elif str(a.id) not in apart:
                out[a.id] = verdict.get("outcome")
    return out


ATTACK = "true_positive_malicious"


async def _main_threat(db: AsyncSession, lead: Alarm) -> Alarm:
    """The alarm the verdict of the case is about: of the attacks found, the most severe; the lead's when it is as severe,
    else the earliest. With no attack, what stayed undetermined; with neither, the lead."""
    all_ = await groups(db, lead)
    known = await _verdicts(db, [a for g in all_ for a in g.alarms])
    best: tuple[tuple[int, int], Alarm] | None = None
    for g in all_:  # the lead's first, then in time order: only a more serious one takes its place
        of = _found(g, known)
        if of is None:
            continue
        verdict = known[of.id].result["verdict"]
        outcome = verdict.get("outcome")
        severity = (verdict.get("severity") or {}).get("value")
        rank = (0 if outcome == ATTACK else 1 if outcome is None else 2,
                SEVERITIES.index(severity) if severity in SEVERITIES else SEVERITIES.index(of.severity))
        if best is None or rank < best[0]:
            best = (rank, of)
    if best is None or best[0][0] == 2 or lead in next(g for g in all_ if best[1] in g.alarms).alarms:
        return lead
    return best[1]


async def _settle(db: AsyncSession, run: AiRun) -> None:
    """The analyses have ended: the run is the case's verdict, and moves to the alarm of the main threat, which leads the
    case. A verdict asked for by a rejection stays where the rejected one is; one that Nexum asked for because alarms
    joined begins a new investigation when what joined is worse than what the case was about."""
    if await db.scalar(select(AiRun.id).where(AiRun.investigation_id == run.investigation_id, AiRun.of_case).limit(1)):
        await db.execute(update(AiRun).where(AiRun.id == run.id).values(of_case=True))  # a request on a case's verdict
    found = await _case_of(db, run)
    if found is None:
        return
    lead, case = found
    all_ = await groups(db, lead)
    if len(all_) < 2 or not await _verdicts(db, [a for g in all_ for a in g.alarms]):
        return
    await db.execute(update(AiRun).where(AiRun.id == run.id).values(of_case=True))
    if run.question and run.trigger == "manual":
        return
    conf = await ai_settings.resolve(db, run.tenant_id, run.organization_id)
    if not conf.values["guardrails"]["case_main_threat"]:
        return
    target = await _main_threat(db, lead)
    if target.id == lead.id:
        return
    await db.scalar(select(Case.id).where(Case.id == case.id).with_for_update())
    try:
        async with db.begin_nested():
            await db.execute(update(AiRun).where(AiRun.id == run.id).values(
                alarm_id=target.id, question=None, investigation_id=run.id))
            await db.flush()
    except IntegrityError:
        return  # an analyst is having that alarm investigated: the verdict stays with the lead
    # The case's verdicts not approved yet follow its lead: an alarm that leaves the case has only its own.
    old = list((await db.scalars(select(AiRun.id).where(
        AiRun.alarm_id == lead.id, AiRun.of_case, AiRun.id != run.id, AiRun.status.in_(("succeeded", "failed")),
        AiRun.review_state.is_distinct_from("approved")))).all())
    if old:
        await db.execute(update(AiRun).where(AiRun.id.in_(old)).values(alarm_id=target.id))
        await db.execute(update(InvestigationStep).where(InvestigationStep.run_id.in_(old)).values(alarm_id=target.id))
    await set_lead(db, case, target)
    await take_over(db, case, lead, target)
    await standing.hold(db, [lead.id])  # its own verdict, decided with the case
    history.record(db, run.tenant_id, target.id, "case_verdict_moved", run_id=str(run.id), automatic=True, case=case_label(case))


async def _case_of(db: AsyncSession, run: AiRun) -> tuple[Alarm, Case] | None:
    """The alarm and the case of a run that decides a case, when its alarms are to be analysed first."""
    alarm = await db.get(Alarm, run.alarm_id)
    if run.kind != "investigation" or run.trigger == TRIGGER or alarm is None or alarm.case_id is None:
        return None
    case = await db.get(Case, alarm.case_id)
    if case is None or case.lead_alarm_id != alarm.id:
        return None
    # A request on the verdict is answered at once; one that Nexum makes says which alarms joined the case.
    if run.question and run.trigger == "manual" and await standing.rejected_for(
            db, alarm.id, run.question, run.created_at) is None:
        return None
    return alarm, case


async def plan(db: AsyncSession, run: AiRun, again: bool = False) -> list[uuid.UUID]:
    """Create the analyses the run waits for (in the caller's transaction, the run locked or not committed yet), once.
    `again`: of every alarm, those with a verdict included. Returns the new ones, to hand to the workers."""
    created = await _create(db, run, again)
    await db.flush()
    n = len((await db.scalars(select(AiRun.id).where(AiRun.case_run_id == run.id))).all())
    await db.execute(update(AiRun).where(AiRun.id == run.id).values(case_analyses=n))
    if created:
        emit("case.analyses.started", run_id=str(run.id), analyses=len(created))
    return created


async def _create(db: AsyncSession, run: AiRun, again: bool) -> list[uuid.UUID]:
    found = await _case_of(db, run)
    if found is None:
        return []
    alarm, case = found
    conf = await ai_settings.resolve(db, run.tenant_id, run.organization_id)
    rules = conf.values["correlation"]
    limit = rules["case_analyses"] if rules["enabled"] and rules["grouping"] else 0
    if not limit:
        return []
    all_ = await groups(db, alarm)
    if len(all_) < 2:
        return []  # one threat: this run is its investigation
    known = {} if again else await _verdicts(db, [a for g in all_ for a in g.alarms])
    todo = [g for g in all_[1:] if _found(g, known) is None]
    todo.sort(key=lambda g: min(SEVERITIES.index(a.severity) for a in g.alarms))  # the most severe first
    # The lead's own, whatever the limit; not for a question, which goes on from the verdict there is.
    own = [all_[0]] if _found(all_[0], known) is None and not run.question else []
    for g in todo[limit:]:
        guardrail_events.record(db, "case_analyses", tenant_id=run.tenant_id, organization_id=run.organization_id,
                                alarm_id=g.first.id, detail=case_label(case))
    created: list[uuid.UUID] = []
    for g in [*own, *todo[:limit]]:
        busy = await db.scalar(select(AiRun.id).where(AiRun.alarm_id == g.first.id, AiRun.id != run.id,
                                                      AiRun.status.in_(ACTIVE)).limit(1))
        if busy:  # already going on (an analyst's, or one of a case's run that was stopped): the case waits for it
            await db.execute(update(AiRun).where(AiRun.id == busy).values(case_run_id=run.id))
            continue
        new = uuid.uuid4()
        try:
            async with db.begin_nested():
                db.add(AiRun(id=new, investigation_id=new, tenant_id=run.tenant_id, organization_id=run.organization_id,
                             alarm_id=g.first.id, mode=conf.mode, trigger=TRIGGER, status="queued", kind="investigation",
                             requested_by=run.requested_by, requested_label=run.requested_label, case_run_id=run.id,
                             # Before the verdict it is made for: that one is the alarm's latest, also where both are.
                             created_at=run.created_at - timedelta(microseconds=1)))
                await db.flush()
        except IntegrityError:
            continue  # started meanwhile
        created.append(new)
        await audit.record(db, system_actor(), "ai.analysis.requested", tenant_id=run.tenant_id, target_type="alarm",
                           target_id=g.first.id, target_label=f"{alarm_label(g.first)} {g.first.title[:200]}".strip(),
                           changes={"mode": conf.mode, "run_id": str(new), "kind": "investigation", "trigger": TRIGGER,
                                    "case_id": str(case.id)})
        history.record(db, run.tenant_id, g.first.id, "investigation_requested", run_id=str(new), automatic=True,
                       case=case_label(case))
    return created


async def _waiting(db: AsyncSession, run_id: uuid.UUID) -> bool:
    return await db.scalar(select(AiRun.id).where(AiRun.case_run_id == run_id, AiRun.status.in_(ACTIVE)).limit(1)) is not None


async def waits(run_id: uuid.UUID) -> bool:
    """Before a queued run is taken: starts the analyses of its case, once, and says whether some are still going on. The
    run stays queued meanwhile and is handed to the workers again when the last one ends (`ended`). A failure here never
    stops the case's investigation: it goes on without them."""
    async with session_scope("platform") as pdb:
        run = await pdb.get(AiRun, run_id)
        if run is None or run.status != "queued" or run.kind != "investigation" or run.trigger == TRIGGER:
            return False
        if run.trigger == "automatic" and not await working.organization_works(run.organization_id):
            return False
        tenant_id = run.tenant_id
    created: list[uuid.UUID] = []
    try:
        async with session_scope("tenant", tenant_id) as db:
            run = await db.scalar(select(AiRun).where(AiRun.id == run_id).with_for_update())
            if run is None or run.status != "queued":
                return False
            if run.case_analyses is None:
                created = await plan(db, run)
            waiting = await _waiting(db, run_id)
            if not waiting:
                await _settle(db, run)
            await db.commit()
    except Exception as exc:  # noqa: BLE001 - the case is investigated as before, its alarms assessed with it
        emit_error("case.analyses.failed", exc, run_id=str(run_id))
        async with session_scope("tenant", tenant_id) as db:
            await db.execute(update(AiRun).where(AiRun.id == run_id, AiRun.case_analyses.is_(None)).values(case_analyses=0))
            await db.commit()
        return False
    for rid in created:
        await runs.enqueue(rid)
    return waiting


async def ended(run: AiRun) -> None:
    """An analysis ended, however it did: the case's run goes on when it was the last."""
    if run.case_run_id is None:
        return
    async with session_scope("tenant", run.tenant_id) as db:
        waiting = await _waiting(db, run.case_run_id)
    if not waiting:
        await runs.enqueue(run.case_run_id)


async def covered(db: AsyncSession, alarm: Alarm) -> set[str]:
    """The alarms an analysis assesses with its own: those of its group."""
    case = await db.get(Case, alarm.case_id) if alarm.case_id else None
    lead = await db.get(Alarm, case.lead_alarm_id) if case is not None and case.lead_alarm_id else None
    if lead is None:
        return set()
    group = next((g for g in await groups(db, lead) if any(a.id == alarm.id for a in g.alarms)), None)
    return {str(a.id) for a in group.alarms if a.id != alarm.id} if group else set()


FIELDS = ("outcome", "confidence", "category", "summary")


async def results(db: AsyncSession, run: AiRun) -> list[dict[str, Any]]:
    """What the investigations of the case's alarms concluded, for the case's verdict: one per group, in time order.
    `main`: the one of the threat the verdict is about."""
    found = await _case_of(db, run) if run.case_analyses is not None else None
    if found is None:
        return []
    alarm, _ = found
    all_ = await groups(db, alarm)
    if len(all_) < 2:
        return []
    known = await _verdicts(db, [a for g in all_ for a in g.alarms])
    out = []
    for g in sorted(all_, key=lambda x: (event_at(x.first), str(x.first.id))):
        of = _found(g, known)
        if of is None:
            continue
        v = known[of.id].result["verdict"]
        left_out = _not_the_same(v)
        out.append({
            "run_id": str(known[of.id].id), "alarm_id": str(of.id), "ref": of.external_ref, "title": of.title[:300],
            "severity": (v.get("severity") or {}).get("value"),
            **({"main": True} if alarm in g.alarms else {}), **{k: v.get(k) for k in FIELDS},
            "evidence": [str(e.get("finding") or "") for e in v.get("evidence") or []][:8],
            "events": [{k: e.get(k) for k in ("title", "at", "status", "entities")} for e in v.get("events") or []][:10],
            "open_questions": [q.get("question") for q in v.get("questions") or []
                               if q.get("status") in ("inconclusive", "unverified")][:5],
            # The group's other alarms, assessed with this one: with the reason of those found to be something else.
            "with": [{"ref": a.external_ref, "title": a.title[:300],
                      **({"not_the_same": left_out[str(a.id)]} if left_out.get(str(a.id)) else {})}
                     for a in g.alarms if a.id != of.id]})
    return out


async def listed(db: AsyncSession, run_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[dict[str, Any]]]:
    """The analyses each run started or waited for, for its page."""
    if not run_ids:
        return {}
    out: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for r, ref, title in (await db.execute(
            select(AiRun, Alarm.external_ref, Alarm.title).join(Alarm, Alarm.id == AiRun.alarm_id)
            .where(AiRun.case_run_id.in_(run_ids)).order_by(AiRun.created_at, Alarm.external_ref))).all():
        v = (r.result or {}).get("verdict") or {} if r.status == "succeeded" else {}
        out.setdefault(r.case_run_id, []).append({
            "run_id": str(r.id), "alarm_id": str(r.alarm_id), "ref": ref, "title": title, "status": r.status,
            "outcome": v.get("outcome"), "confidence": v.get("confidence"), "error_code": r.error_code,
            "started_at": r.started_at, "finished_at": r.finished_at})
    return out


async def stop(db: AsyncSession, run_id: uuid.UUID, by: str) -> list[uuid.UUID]:
    """The case's investigation is stopped: so are the analyses it started. Returns those running, for the caller to ask
    their workers to stop."""
    mine = (AiRun.case_run_id == run_id, AiRun.trigger == TRIGGER)
    await db.execute(update(AiRun).where(*mine, AiRun.status == "queued").values(
        status="failed", error_code="stopped", error_message=by[:500], finished_at=runs.now(), review_state=None))
    return list((await db.scalars(select(AiRun.id).where(*mine, AiRun.status == "running"))).all())
