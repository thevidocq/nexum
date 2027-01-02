"""`sim report`: what Nexum made of the running scenario compared with what really happened, for the scenarios whose alarms
are written as activities (simulator/enterprise; docs/SIMULATOR.md, *Report*). Reads only, and asks no model.

Two questions. Which alarms belong together: an attack is together when all its alarms are in one case. And what they are:
each alarm with the outcome it would end with if the verdicts were approved, as in the evaluation of the cases. With sources of
more than one SIEM, the same measures for each of them."""

import uuid
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cases import analyses
from app.cases.membership import case_label
from app.core.db import session_scope
from app.models import AiRun, Alarm, Case, Connector, InvestigationStep, Organization, Tenant
from app.sim import evaluation as ev
from app.sim import service as sim
from app.sim.evaluation_cases import judge

# The outcomes that say why there was no attack: closing an alarm with another legitimate one is no mistake on the attack, but the
# rule to correct, or the habit to know, is lost. An authorized activity is not here: the line between it and a habit is thin.
EXACT = ("false_positive", "benign")
SIEMS = {"sentinel": "Microsoft Sentinel", "splunk": "Splunk Enterprise Security", "secops": "Google SecOps"}


@dataclass
class Attack:
    kind: str
    organization: str
    siem: str
    cases: dict[str, int]      # how many of its alarms are in each case; "" in none
    others: int = 0            # alarms of something else in the same cases

    @property
    def together(self) -> bool:
        return len(self.cases) == 1 and "" not in self.cases


@dataclass
class Judged:
    ref: str
    title: str
    organization: str
    siem: str
    expected: str
    outcome: str | None
    result: str
    why: str


@dataclass
class Work:
    """What the investigations took on the sources of a SIEM."""
    investigations: int = 0
    minutes: float = 0           # all together
    queries: int = 0
    unanswered: int = 0          # queries refused by Nexum or by the source


@dataclass
class Report:
    alarms: int = 0
    attacks: list[Attack] = field(default_factory=list)
    mixed: dict[str, dict[str, int]] = field(default_factory=dict)  # case: its activities, when more than one, with their alarms
    cases: int = 0
    judged: list[Judged] = field(default_factory=list)
    waiting: Counter[str] = field(default_factory=Counter)  # alarms of known truth without a verdict, by SIEM
    work: dict[str, Work] = field(default_factory=dict)     # by SIEM


async def _outcomes(db: AsyncSession, alarms: list[Alarm]) -> dict[uuid.UUID, str | None]:
    """How each alarm would end: with the verdict of its case when it links it, else with its own. Without one it is not here."""
    out: dict[uuid.UUID, str | None] = {}
    for case_id in {a.case_id for a in alarms if a.case_id}:
        case = await db.get(Case, case_id)
        if case is None:
            continue
        out |= await analyses.outcomes(db, case)
        run = await _last(db, AiRun.case_id == case_id)
        if run is not None:
            verdict = run.result["verdict"]
            linked = {run.alarm_id, *(uuid.UUID(x["alarm_id"]) for x in (verdict.get("chain") or {}).get("alarms") or [])}
            out |= {a.id: verdict.get("outcome") for a in alarms if a.id in linked and a.case_id == case_id}
    for alarm in alarms:
        if alarm.case_id is None:
            run = await _last(db, AiRun.alarm_id == alarm.id, AiRun.case_id.is_(None))
            if run is not None:
                out[alarm.id] = run.result["verdict"].get("outcome")
    return out


async def _last(db: AsyncSession, *where: Any) -> AiRun | None:
    run = await db.scalar(select(AiRun).where(*where, AiRun.status == "succeeded").order_by(AiRun.created_at.desc()).limit(1))
    return run if run is not None and (run.result or {}).get("verdict") else None


async def _work(db: AsyncSession, siems: dict[uuid.UUID, str]) -> dict[str, Work]:
    """`siems`: of each alarm. Of the investigations that ended with a verdict, those of the cases included."""
    out = {siem: Work() for siem in sorted(set(siems.values()))}
    runs = {r.id: r for r in await db.scalars(select(AiRun).where(
        AiRun.alarm_id.in_(siems), AiRun.status == "succeeded", AiRun.kind == "investigation"))}
    for r in runs.values():
        w = out[siems[r.alarm_id]]
        w.investigations += 1
        if r.started_at and r.finished_at:
            w.minutes += (r.finished_at - r.started_at).total_seconds() / 60
    for run_id, status, n in (await db.execute(
            select(InvestigationStep.run_id, InvestigationStep.status, func.count())
            .where(InvestigationStep.run_id.in_(runs), InvestigationStep.kind == "query")
            .group_by(InvestigationStep.run_id, InvestigationStep.status))).all():
        w = out[siems[runs[run_id].alarm_id]]
        w.queries += n
        w.unanswered += n if status in ("refused", "failed") else 0
    return out


async def report() -> Report:
    known = {(t["source"], t["incident"]): t for t in await sim.call("GET", "/_sim/truth")}
    async with session_scope("platform") as db:
        tenant_id = await db.scalar(select(Tenant.id).where(Tenant.simulated.is_(True))
                                    .order_by(Tenant.created_at.desc()).limit(1))
    if tenant_id is None:
        raise sim.SimError("No simulated tenant: run `sim load` first (see docs/SIMULATOR.md).")
    async with session_scope("tenant", tenant_id) as db:
        codes = dict((await db.execute(select(Organization.id, Organization.code))).all())
        sources = {c.id: c for c in await db.scalars(select(Connector).where(Connector.simulated.is_(True)))}
        keys = {c.id: sim.source_key(c) for c in sources.values()}
        found_alarms = (await db.scalars(select(Alarm).where(Alarm.connector_id.in_(sources)).order_by(Alarm.created_at))).all()
        truth = {a.id: t for a in found_alarms if (t := known.get((keys[a.connector_id], a.external_id)))}
        alarms = [a for a in found_alarms if a.id in truth]
        ids = {a.case_id for a in alarms if a.case_id}
        labels = {c.id: case_label(c) for c in await db.scalars(select(Case).where(Case.id.in_(ids)))}
        outcomes = await _outcomes(db, alarms)
        siems = {a.id: sources[a.connector_id].type for a in alarms}
        found = compare(alarms, truth, codes, labels, outcomes, siems)
        found.work = await _work(db, siems)
    return found


def compare(alarms: list[Alarm], truth: dict[uuid.UUID, dict], codes: dict[uuid.UUID, str], labels: dict[uuid.UUID, str],
            outcomes: dict[uuid.UUID, str | None], siems: dict[uuid.UUID, str]) -> Report:
    found = Report(alarms=len(alarms), cases=len(labels))
    activities: dict[tuple[uuid.UUID, str], list[Alarm]] = {}
    inside: dict[uuid.UUID, Counter[str]] = {}
    for a in alarms:
        t = truth[a.id]
        activities.setdefault((a.organization_id, t["activity"]), []).append(a)
        if a.case_id:
            inside.setdefault(a.case_id, Counter())[t["activity"]] += 1
        if t["expected"] is None:
            continue
        if a.id not in outcomes:
            found.waiting[siems[a.id]] += 1
            continue
        found.judged.append(Judged(a.external_ref or "", a.title, codes[a.organization_id], siems[a.id],
                                   t["expected"], outcomes[a.id],
                                   judge(t["expected"], outcomes[a.id]), t["why"]))
    kinds = {(a.organization_id, truth[a.id]["activity"]): truth[a.id] for a in alarms}
    for (organization_id, activity), of in activities.items():
        known = kinds[organization_id, activity]
        if known["expected"] != "malicious" or len(of) < 2:
            continue
        cases = Counter(a.case_id for a in of)
        found.attacks.append(Attack(known["kind"], codes[organization_id], siems[of[0].id],
                                    {labels.get(c, "") if c else "": n for c, n in cases.items()},
                                    sum(sum(inside[c].values()) - n for c, n in cases.items() if c)))
    names = {(codes[o], activity): known["kind"] for (o, activity), known in kinds.items()}
    for case_id, parts in inside.items():
        if len(parts) > 1:
            code = codes[next(a.organization_id for a in alarms if a.case_id == case_id)]
            mixed: Counter[str] = Counter()
            for activity, n in parts.items():
                mixed[names[code, activity]] += n
            found.mixed[labels[case_id]] = dict(mixed)
    return found


def _by_siem(r: Report) -> list[str]:
    """The same measures for each SIEM, side by side."""
    out = ["", "By SIEM:"]
    for titles in (("attacks", "verdicts", "", "un-", "without", "minutes", "queries"),
                   ("together", "right", "wrong", "decided", "verdict", "each", "refused")):
        out.append(f"  {'':<28}" + "".join(f"{x:>10}" for x in titles))
    for siem, w in r.work.items():
        attacks, judged = [a for a in r.attacks if a.siem == siem], [j for j in r.judged if j.siem == siem]
        count = Counter(j.result for j in judged)
        together = f"{sum(a.together for a in attacks)}/{len(attacks)}"
        minutes = f"{w.minutes / w.investigations:.0f}" if w.investigations else "-"
        out.append(f"  {SIEMS.get(siem, siem):<28}{together:>10}{f'{count[ev.RIGHT]}/{len(judged)}':>10}{count[ev.WRONG]:>10}"
                   f"{count[ev.UNDECIDED]:>10}{r.waiting[siem]:>10}{minutes:>10}{f'{w.unanswered}/{w.queries}':>10}")
    return out


def lines(r: Report) -> list[str]:
    """For the console."""
    together = [a for a in r.attacks if a.together]
    out = [f"{r.alarms} alarms, {r.cases} cases.", "",
           f"Attacks whose alarms are all in one case: {len(together)} of {len(r.attacks)}."]
    for a in r.attacks:
        where = ", ".join(f"{label or 'no case'} ({n})" for label, n in sorted(a.cases.items()))
        out.append(f"  {'ok' if a.together else 'NO'}  {a.organization:<5} {a.kind:<18} {where}"
                   + (f"; {a.others} alarms of something else with them" if a.others else ""))
    out += ["", f"Cases with alarms of different activities: {len(r.mixed)} of {r.cases}."]
    for label, parts in sorted(r.mixed.items()):
        out.append(f"  {label:<9} {', '.join(f'{kind} ({n})' for kind, n in parts.items())}")
    count = Counter(j.result for j in r.judged)
    out += ["", f"Verdicts: right {count[ev.RIGHT]} of {len(r.judged)}, wrong {count[ev.WRONG]}, undecided {count[ev.UNDECIDED]}"
                f"; alarms without a verdict {r.waiting.total()}."]
    for j in r.judged:
        if j.result != ev.RIGHT:
            out.append(f"  {j.result.upper():<10} {j.organization:<5} {j.ref:<6} {j.title}: expected {j.expected}, "
                       f"ends {j.outcome or 'undetermined'}")
            out.append(f"  {'':<10} what decides: {j.why}")
    exact = [j for j in r.judged if j.expected in EXACT]
    if exact:
        named = sum(j.outcome == j.expected for j in exact)
        out += ["", f"False positives and benign activities with their own outcome: {named} of {len(exact)}."]
        out += [f"  {'OTHER':<10} {j.organization:<5} {j.ref:<6} {j.title}: expected {j.expected}, ends {j.outcome}"
                for j in exact if j.result == ev.RIGHT and j.outcome != j.expected]
    missed = [j.ref for j in r.judged if j.expected == "malicious" and j.result == ev.WRONG]
    if len(r.work) > 1:
        out += _by_siem(r)
    return [*out, "", f"Attacks that would be closed as legitimate: {', '.join(missed) or 'none'}."]
