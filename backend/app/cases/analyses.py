"""The analyses of a case (docs/DESIGN.md, *A case: every alarm investigated*). The verdict of a case comes after the
investigation of each of its alarms, each as full as if the alarm were alone: a run of its own, on that alarm, that
belongs to the case's (`case_run_id`). The case's run (`case_id`) waits, queued, until they end; then it gives the one
verdict with all of them in hand, about the most serious threat found (`cases.main_alarm_id`): the story from the first
alarm, the outcome of the worst.

Alarms of the same threat (the same detection, or a MITRE tactic in common, on the same account or host) are one
analysis: the first of them is investigated and the others are assessed with it. Likeness is only a guess made before
anyone looked: an alarm with a verdict of its own always counts by itself, and one that the investigation it was put
with found to be something else is taken from it, and investigated in turn before the case's verdict (`_split`). A
case of one threat not investigated yet has no analyses: the case's run is its investigation; when one of its alarms
has a verdict, the case's run goes on from it. An alarm that already has a verdict that was not rejected is not
investigated again, unless the whole case is. At most `case_analyses` start for one run beside that of the alarm it
starts from (0: none)."""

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
from app.cases.locks import lock_cases
from app.cases.membership import alarm_label, case_label, members, set_main
from app.cases.timing import event_at
from app.core.db import session_scope
from app.core.logging import emit, emit_error
from app.domain.alarm_states import OPEN_STATES
from app.domain.severity import SEVERITIES, rank
from app.guardrails import events as guardrail_events
from app.investigation import alarm_steps
from app.models import AiRun, Alarm, AlarmEntity, Case, GuardrailEvent, InvestigationStep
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


async def groups(db: AsyncSession, case: Case) -> list[Group]:
    """The open alarms of the case by threat, in time order. What the investigations found comes before likeness: an alarm
    with a verdict leads a group of its own, and never covers one that it found to be something else."""
    alarms = sorted((a for a in await members(db, case.id) if a.state in OPEN_STATES), key=_in_time)
    accounts: dict[uuid.UUID, set] = {}
    hosts: dict[uuid.UUID, set] = {}
    for e in (await db.scalars(select(AlarmEntity).where(AlarmEntity.alarm_id.in_([a.id for a in alarms]),
                                                         AlarmEntity.type.in_((*IDENTITY, *MACHINE))))).all():
        (accounts if e.type in IDENTITY else hosts).setdefault(e.alarm_id, set()).update(keys(e.type, e.value))
    apart = (await ai_settings.resolve(db, case.tenant_id, case.organization_id)).values["guardrails"]["duplicate_address"]
    addresses = await addresses_of(db, [a.id for a in alarms]) if apart and len(alarms) > 1 else {}
    known = await verdicts(db, alarms)
    unlike = {i: _not_the_same(run.result["verdict"]) for i, run in known.items()}
    out = [Group(a) for a in alarms if a.id in known]
    for a in alarms:
        if a.id in known:
            continue
        # Compared with the one investigated for the group, never with one it was only put beside.
        home = next((g for g in out if str(a.id) not in unlike.get(g.first.id, {})
                     and _alike(g.first, a, accounts, hosts, addresses)), None)
        if home is not None:
            home.others.append(a)
        else:
            out.append(Group(a))
    return sorted(out, key=lambda g: _in_time(g.first))


def _begun_for(analysis: AiRun, run: AiRun) -> bool:
    """The analysis was started for this run (`_start` puts it just before it), not found going on."""
    return analysis.created_at >= run.created_at - timedelta(milliseconds=1)


def _in_time(alarm: Alarm) -> tuple[Any, str]:
    return event_at(alarm), str(alarm.id)


async def verdicts(db: AsyncSession, alarms: list[Alarm]) -> dict[uuid.UUID, AiRun]:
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
    return group.first if group.first.id in known else None


async def _known(db: AsyncSession, run: AiRun, all_: list[Group]) -> dict[uuid.UUID, AiRun]:
    """The verdicts the case's run goes on from. In a case of one threat, not that of the investigation the run itself
    continues: it has it already."""
    known = await verdicts(db, [a for g in all_ for a in g.alarms])
    if len(all_) < 2:
        return {k: r for k, r in known.items() if r.investigation_id != run.investigation_id}
    return known


def _not_the_same(verdict: dict[str, Any]) -> dict[str, str | None]:
    """The alarms that an investigation found to be something else, by their id, with the reason."""
    return {x.get("alarm_id"): x.get("reason") for x in (verdict.get("chain") or {}).get("left_out") or []}


async def outcomes(db: AsyncSession, case: Case) -> dict[uuid.UUID, str | None]:
    """What each alarm of the case was found to be by its own investigation; an alarm like another, by that one's. Those
    not investigated are not here."""
    out: dict[uuid.UUID, str | None] = {}
    all_ = await groups(db, case)
    known = await verdicts(db, [a for g in all_ for a in g.alarms])
    for g in all_:
        of = _found(g, known)
        if of is None:
            continue
        out |= {a.id: known[of.id].result["verdict"].get("outcome") for a in g.alarms}
    return out


ATTACK = "true_positive_malicious"


def _severity(verdict: dict[str, Any]) -> str | None:
    """The severity an investigation gave the alarm (`from` is the one it had)."""
    return (verdict.get("severity") or {}).get("to")


async def _main_threat(db: AsyncSession, case: Case, now: Alarm) -> Alarm:
    """The alarm the verdict of the case is about: of the attacks found, the most severe by its investigation, then by
    the severity it came in with; the one it is about `now` when it is as severe, else the earliest. With no attack, what
    stayed undetermined; with neither, the same as now."""
    all_ = await groups(db, case)
    known = await verdicts(db, [a for g in all_ for a in g.alarms])
    best: tuple[tuple[int, int, int, bool], Group, Alarm] | None = None
    for g in all_:  # in time order: only a more serious one takes the place of another
        of = _found(g, known)
        if of is None:
            continue
        verdict = known[of.id].result["verdict"]
        outcome = verdict.get("outcome")
        severity = _severity(verdict)
        place = (0 if outcome == ATTACK else 1 if outcome is None else 2,
                 -rank(severity if severity in SEVERITIES else of.severity),
                 -rank(of.severity),
                 all(a.id != now.id for a in g.alarms))
        if best is None or place < best[0]:
            best = (place, g, of)
    if best is None or best[0][0] == 2 or not best[0][3]:
        return now
    return best[2]


async def _settle(db: AsyncSession, run: AiRun) -> None:
    """The analyses have ended: the run gives the verdict of the case, about its main threat. A verdict asked for by a
    rejection stays about what the rejected one was; one that Nexum asked for because alarms joined begins a new
    investigation when what joined is worse than what the case was about."""
    if await db.scalar(select(AiRun.id).where(AiRun.investigation_id == run.investigation_id, AiRun.of_case).limit(1)):
        await db.execute(update(AiRun).where(AiRun.id == run.id).values(of_case=True))  # a request on a case's verdict
    found = await _case_of(db, run)
    if found is None:
        return
    alarm, case = found
    all_ = await groups(db, case)
    if not await _known(db, run, all_):
        return
    await db.execute(update(AiRun).where(AiRun.id == run.id).values(of_case=True))
    if run.question and run.trigger == "manual":
        return
    conf = await ai_settings.resolve(db, run.tenant_id, run.organization_id)
    if not conf.values["guardrails"]["case_main_threat"]:
        return
    target = await _main_threat(db, case, alarm)
    if target.id != alarm.id:
        await db.execute(update(AiRun).where(AiRun.id == run.id).values(
            alarm_id=target.id, question=None, investigation_id=run.id))
        history.record(db, run.tenant_id, target.id, "case_verdict_moved", run_id=str(run.id), automatic=True,
                       case=case_label(case))
    await set_main(db, case, target)


async def _case_of(db: AsyncSession, run: AiRun) -> tuple[Alarm, Case] | None:
    """The alarm and the case of a run that decides a case, when its alarms are to be analysed first."""
    alarm = await db.get(Alarm, run.alarm_id)
    case = await db.get(Case, run.case_id) if run.case_id is not None else None
    if run.kind != "investigation" or alarm is None or case is None:
        return None
    # A request on the verdict is answered at once; one that Nexum makes says which alarms joined the case.
    if run.question and run.trigger == "manual" and await standing.rejected_for(
            db, alarm.id, case.id, run.question, run.created_at) is None:
        return None
    return alarm, case


def alone(run: AiRun, alarm: Alarm | None) -> bool:
    """The run is about one alarm of a case, not about the case, whose verdict decides it."""
    return run.case_id is None and alarm is not None and alarm.case_id is not None


async def plan(db: AsyncSession, run: AiRun, again: bool = False) -> list[uuid.UUID]:
    """Create the analyses the run waits for (in the caller's transaction, the run locked or not committed yet), once.
    `again`: of every alarm, those with a verdict included. Returns the new ones, to hand to the workers."""
    created = await _create(db, run, again)
    await _count(db, run, created)
    return created


async def _split(db: AsyncSession, run: AiRun) -> list[uuid.UUID]:
    """The analyses have ended: starts those of the alarms they found to be something else than the one they were put with,
    which nobody has looked at, each once for a run and within its limit (an alarm that only joined meanwhile waits for the
    next one); and again those that were ending, stopped with the case's run before this one, when this one began."""
    found = await _case_of(db, run)
    if found is None:
        return []
    alarm, case = found
    all_ = await groups(db, case)
    known = await verdicts(db, [g.first for g in all_])
    apart = {i for r in known.values() for i in _not_the_same(r.result["verdict"])}
    of = list((await db.scalars(select(AiRun).where(AiRun.case_run_id == run.id))).all())
    made = {r.alarm_id for r in of}
    stopped = {r.alarm_id for r in of if r.error_code == "stopped" and r.trigger == TRIGGER and not _begun_for(r, run)} \
        - {r.alarm_id for r in of if _begun_for(r, run)}
    again = [g for g in all_ if g.first.id in stopped and g.first.id not in known]
    todo = [g for g in all_ if g.first.id not in known and g.first.id not in made and str(g.first.id) in apart]
    limit = await _limit(db, run)
    if not (todo or again) or not limit:
        return []
    left = max(0, limit - len(made - {alarm.id}))
    created = await _start(db, run, case, [*again, *await _within(db, run, case, todo, left)])
    await _count(db, run, created)
    return created


async def _count(db: AsyncSession, run: AiRun, created: list[uuid.UUID]) -> None:
    await db.flush()
    n = len((await db.scalars(select(AiRun.id).where(AiRun.case_run_id == run.id))).all())
    await db.execute(update(AiRun).where(AiRun.id == run.id).values(case_analyses=n))
    if created:
        emit("case.analyses.started", run_id=str(run.id), analyses=len(created))


async def _limit(db: AsyncSession, run: AiRun) -> int:
    return (await ai_settings.resolve(db, run.tenant_id, run.organization_id)).values["correlation"]["case_analyses"]


async def _within(db: AsyncSession, run: AiRun, case: Case, todo: list[Group], limit: int) -> list[Group]:
    """Those the limit allows, the most severe first; the others are recorded as held back by it, once for the run."""
    todo = sorted(todo, key=lambda g: min(-rank(a.severity) for a in g.alarms))
    said = set((await db.scalars(select(GuardrailEvent.alarm_id).where(
        GuardrailEvent.guardrail == "case_analyses", GuardrailEvent.created_at >= run.created_at,
        GuardrailEvent.alarm_id.in_([g.first.id for g in todo[limit:]])))).all())
    for g in todo[limit:]:
        if g.first.id in said:
            continue
        guardrail_events.record(db, "case_analyses", tenant_id=run.tenant_id, organization_id=run.organization_id,
                                alarm_id=g.first.id, detail=case_label(case))
    return todo[:limit]


async def _create(db: AsyncSession, run: AiRun, again: bool) -> list[uuid.UUID]:
    found = await _case_of(db, run)
    if found is None:
        return []
    alarm, case = found
    limit = await _limit(db, run)
    if not limit:
        return []
    all_ = await groups(db, case)
    known = await _known(db, run, all_)
    if len(all_) < 2 and not (again and known):
        return []  # one threat: this run is its investigation, or goes on from the one there is
    if again:
        known = {}
    main = next((g for g in all_ if any(a.id == alarm.id for a in g.alarms)), all_[0])
    todo = [g for g in all_ if g is not main and _found(g, known) is None]
    # That of the alarm it starts from, whatever the limit; not for a question, which goes on from the verdict there is.
    own = [main] if _found(main, known) is None and not run.question else []
    return await _start(db, run, case, [*own, *await _within(db, run, case, todo, limit)])


async def _start(db: AsyncSession, run: AiRun, case: Case, order: list[Group]) -> list[uuid.UUID]:
    """An investigation of the first alarm of each group, that the case's run waits for."""
    conf = await ai_settings.resolve(db, run.tenant_id, run.organization_id)
    created: list[uuid.UUID] = []
    for i, g in enumerate(order):
        busy = await db.scalar(select(AiRun.id).where(AiRun.alarm_id == g.first.id, AiRun.case_id.is_(None),
                                                      AiRun.status.in_(ACTIVE)).limit(1))
        if busy:  # already going on (an analyst's, or one of a case's run that was stopped): the case waits for it
            await db.execute(update(AiRun).where(AiRun.id == busy).values(case_run_id=run.id))
            # One that waits (for room, for its organization) is from now on as the case's run is: not kept waiting for
            # hours when an analyst asked for that.
            await db.execute(update(AiRun).where(AiRun.id == busy, AiRun.status == "queued", AiRun.trigger == "automatic")
                             .values(trigger=TRIGGER, not_before=None,
                                     created_at=run.created_at - timedelta(microseconds=len(order) - i)))
            continue
        new = uuid.uuid4()
        try:
            async with db.begin_nested():
                db.add(AiRun(id=new, investigation_id=new, tenant_id=run.tenant_id, organization_id=run.organization_id,
                             alarm_id=g.first.id, mode=conf.mode, trigger=TRIGGER, status="queued", kind="investigation",
                             requested_by=run.requested_by, requested_label=run.requested_label, case_run_id=run.id,
                             # Before the verdict it is made for: that one is the alarm's latest, also where both are.
                             # In the order they start (app.ai.turns).
                             created_at=run.created_at - timedelta(microseconds=len(order) - i)))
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
    """Before a queued run is taken: starts the analyses of its case, once, then those of the alarms they found to be
    something else (`_split`), and says whether some are still going on. The run stays queued meanwhile and is handed
    to the workers again when the last one ends (`ended`). A failure here never stops the case's investigation: it
    goes on without them."""
    async with session_scope("platform") as pdb:
        run = await pdb.get(AiRun, run_id)
        if run is None or run.status != "queued" or run.kind != "investigation" or run.case_id is None:
            return False
        if run.trigger == "automatic" and not await working.organization_works(run.organization_id):
            return False
        tenant_id, case_id = run.tenant_id, run.case_id
    created: list[uuid.UUID] = []
    try:
        async with session_scope("tenant", tenant_id) as db:
            await lock_cases(db, [case_id])  # its main alarm may change: before the run (app/cases/locks.py)
            run = await db.scalar(select(AiRun).where(AiRun.id == run_id).with_for_update())
            if run is None or run.status != "queued":
                return False
            if run.case_analyses is None:
                created = await plan(db, run)
            elif not await _waiting(db, run_id):
                created = await _split(db, run)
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
    if case is None:
        return set()
    group = next((g for g in await groups(db, case) if any(a.id == alarm.id for a in g.alarms)), None)
    return {str(a.id) for a in group.alarms if a.id != alarm.id} if group else set()


FIELDS = ("outcome", "confidence", "category", "summary")


async def results(db: AsyncSession, run: AiRun) -> list[dict[str, Any]]:
    """What the investigations of the case's alarms concluded, for the case's verdict: one per group, in time order.
    `main`: the one of the threat the verdict is about."""
    found = await _case_of(db, run) if run.case_analyses is not None else None
    if found is None:
        return []
    alarm, case = found
    all_ = await groups(db, case)
    known = await _known(db, run, all_)
    out = []
    for g in sorted(all_, key=lambda x: (event_at(x.first), str(x.first.id))):
        of = _found(g, known)
        if of is None:
            continue
        v = known[of.id].result["verdict"]
        when = await alarm_steps.searched(db, known[of.id])
        out.append({
            "run_id": str(known[of.id].id), "alarm_id": str(of.id), "ref": of.external_ref, "title": of.title[:300],
            "severity": _severity(v),
            **({"main": True} if any(a.id == alarm.id for a in g.alarms) else {}), **{k: v.get(k) for k in FIELDS},
            "evidence": [alarm_steps.with_period(e.get("finding"), e.get("steps"), when) for e in v.get("evidence") or []][:8],
            "events": [{k: e.get(k) for k in ("title", "at", "status", "entities")} for e in v.get("events") or []][:10],
            "open_questions": [q.get("question") for q in v.get("questions") or []
                               if q.get("status") in ("inconclusive", "unverified")][:5],
            # What it verified, with the detail that a summary leaves out; and what its own check found unsupported.
            "answers": [{**{k: q.get(k) for k in ("question", "status")},
                         "answer": alarm_steps.with_period(q.get("answer"), q.get("steps"), when)}
                        for q in v.get("questions") or []
                        if q.get("status") in ("confirmed", "ruled_out") and q.get("answer")][:8],
            "check_issues": [i["text"] for i in (v.get("check") or {}).get("issues") or []
                             if i.get("code") == "unsupported" and i.get("text")][:4],
            # The group's other alarms, assessed with this one.
            "with": [{"ref": a.external_ref, "title": a.title[:300]} for a in g.others],
            # Those whose investigation found this one to be something else, and why.
            "unlike": [{"ref": x.first.external_ref, "title": x.first.title[:300], "reason": why} for x in all_
                       if x.first.id in known
                       and (why := _not_the_same(known[x.first.id].result["verdict"]).get(str(of.id)))]})
    return out


def _line(run: AiRun, alarm: Alarm, same: list[Alarm], kept: bool) -> dict[str, Any]:
    v = (run.result or {}).get("verdict") or {} if run.status == "succeeded" else {}
    return {"run_id": str(run.id), "alarm_id": str(alarm.id), "ref": alarm.external_ref, "title": alarm.title,
            "status": run.status, "kept": kept, "outcome": v.get("outcome"), "confidence": v.get("confidence"),
            "waits_for_room": run.status == "queued" and run.not_before is not None,
            "error_code": run.error_code, "started_at": run.started_at, "finished_at": run.finished_at,
            "with": [a.external_ref or a.title[:300] for a in same],
            "with_ids": [str(a.id) for a in same]}


async def _made(db: AsyncSession, run_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[tuple[AiRun, Alarm]]]:
    """The analyses each run started or waited for."""
    out: dict[uuid.UUID, list[tuple[AiRun, Alarm]]] = {}
    for r, alarm in (await db.execute(
            select(AiRun, Alarm).join(Alarm, Alarm.id == AiRun.alarm_id)
            .where(AiRun.case_run_id.in_(run_ids)).order_by(AiRun.created_at, Alarm.external_ref))).all():
        out.setdefault(r.case_run_id, []).append((r, alarm))
    return out


async def _going(db: AsyncSession, run: AiRun, made: list[tuple[AiRun, Alarm]]) -> list[dict[str, Any]]:
    """Every alarm of the case while its run goes on, in time order: analysed for this run, analysed before and not again
    (`kept`), or with no analysis of its own (status `here`: this investigation assesses it; `going`, at work on it now)."""
    found = await _case_of(db, run)
    if found is None:
        return [_line(r, a, [], False) for r, a in made]
    all_ = await groups(db, found[1])
    if run.started_at is not None:  # what joined meanwhile is not known to this run
        all_ = [Group(old[0], old[1:]) for g in all_ if (old := [a for a in g.alarms if a.created_at <= run.started_at])]
    known = await verdicts(db, [a for g in all_ for a in g.alarms])
    mine = {a.id: r for r, a in made}
    out: list[dict[str, Any]] = []
    for g in all_:
        of = next((a for a in g.alarms if a.id in mine), None) or _found(g, known)
        if of is None:
            alone_, same = g.first, g.others
            out.append({"run_id": None, "alarm_id": str(alone_.id), "ref": alone_.external_ref, "title": alone_.title,
                        "status": "here", "going": run.status == "running", "kept": False, "outcome": None, "confidence": None,
                        "error_code": None,
                        "started_at": None, "finished_at": None, "with": [a.external_ref or a.title[:300] for a in same],
                        "with_ids": [str(a.id) for a in same]})
            continue
        its = mine.get(of.id) or known[of.id]
        out.append(_line(its, of, [a for a in g.alarms if a.id != of.id], of.id not in mine))
    shown = {x["alarm_id"] for x in out}
    return out + [_line(r, a, [], False) for r, a in made if str(a.id) not in shown]  # it left the case meanwhile


async def listed(db: AsyncSession, items: list[AiRun],
                 steps: dict[uuid.UUID, list[InvestigationStep]]) -> dict[uuid.UUID, list[dict[str, Any]]]:
    """The alarms of the case with their analyses, for the page of each run that decides a case. While it goes on, as they
    are now; once it ended, as it was given them (its steps); when it ended before that, with those the run before it had."""
    ofs = [r for r in items if r.case_id is not None and r.case_analyses is not None]
    if not ofs:
        return {}
    made = await _made(db, [r.id for r in ofs])
    subjects = {a.id: a for a in (await db.scalars(select(Alarm).where(Alarm.id.in_([r.alarm_id for r in ofs])))).all()}
    out: dict[uuid.UUID, list[dict[str, Any]]] = {}
    unread: list[AiRun] = []
    for run in ofs:
        mine = made.get(run.id, [])
        if run.status in ACTIVE:
            out[run.id] = await _going(db, run, mine)
            continue
        given = {s.data.get("run_id"): s.data for s in steps.get(run.id, []) if s.kind == "analysis"}
        lines = []
        for r, a in mine:
            same = (given.pop(str(r.id), None) or {}).get("with") or []
            lines.append({**_line(r, a, [], False), "with": _same(same)})
        for run_id, d in given.items():
            lines.append({"run_id": run_id, "alarm_id": d.get("alarm_id"), "ref": d.get("ref"), "title": d.get("title"),
                          "status": "succeeded", "kept": True, "outcome": d.get("outcome"), "confidence": d.get("confidence"),
                          "error_code": None, "started_at": None, "finished_at": None, "with": _same(d.get("with") or [])})
        if not lines and run.status == "succeeded" and run.alarm_id in subjects:
            lines = [_by_the_case(run, subjects[run.alarm_id], ofs)]
        out[run.id] = lines
        if run.status == "failed" and not any(s.kind == "analysis" for s in steps.get(run.id, [])):
            unread.append(run)
    for run in reversed(unread):  # the oldest first: each may go on from another
        earlier = next((r for r in items if r.case_id == run.case_id and r.created_at < run.created_at), None)
        own = {x["alarm_id"] for x in out[run.id]}
        out[run.id] += [{**x, "kept": True} for x in out.get(earlier.id, []) if x["status"] == "succeeded"
                        and x["alarm_id"] not in own] if earlier is not None else []
    return out


def _by_the_case(run: AiRun, alarm: Alarm, runs_: list[AiRun]) -> dict[str, Any]:
    """Of an investigation of a case that was that of its alarms too (one threat): the alarm its verdict is about, with those
    it was given, now or before in the same investigation."""
    given: set[str] = set()
    for r in runs_:
        if r.investigation_id == run.investigation_id and r.status == "succeeded" and r.created_at <= run.created_at:
            chain = ((r.result or {}).get("verdict") or {}).get("chain") or {}
            given |= {str(x) for k in ("offered", "assessed") for x in chain.get(k) or []}
    return {"run_id": None, "alarm_id": str(alarm.id), "ref": alarm.external_ref, "title": alarm.title, "status": "here",
            "going": False, "kept": False, "outcome": None, "confidence": None, "error_code": None, "started_at": None,
            "finished_at": None, "with": [], "with_ids": sorted(given - {str(alarm.id)})}


def _same(others: list[dict[str, Any]]) -> list[str]:
    """`not_the_same`: in the steps of investigations made before those alarms had a line of their own."""
    return [x.get("ref") or x.get("title") or "" for x in others if not x.get("not_the_same")]


async def stop(db: AsyncSession, run_id: uuid.UUID, by: str) -> list[uuid.UUID]:
    """The case's investigation is stopped: so are the analyses it started. Returns those running, for the caller to ask
    their workers to stop."""
    mine = (AiRun.case_run_id == run_id, AiRun.trigger == TRIGGER)
    await db.execute(update(AiRun).where(*mine, AiRun.status == "queued").values(
        status="failed", error_code="stopped", error_message=by[:500], finished_at=runs.now(), review_state=None))
    return list((await db.scalars(select(AiRun.id).where(*mine, AiRun.status == "running"))).all())
