"""The evaluation of the cases (docs/SIMULATOR.md, *Evaluation of the cases*): alarms that Nexum puts together, of which it
is known what each one is and which belong to the same attack (simulator/evaluation_groups.py).

What counts is how each alarm would end if the verdict were approved: with the case's outcome when the verdict links it,
with its own when the verdict leaves it out. A case is right when every alarm ends as what it is and the alarms of its
attack stay together."""

import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import runs as inv_runs
from app.cases import analyses, grouping
from app.cases.membership import case_label
from app.cases.timing import event_at
from app.core.db import session_scope
from app.core.errors import Conflict
from app.core.logging import emit
from app.investigation import service as investigations
from app.models import AiRun, Alarm, Case
from app.sim import evaluation as ev
from app.sim import service as sim

CODE = "COR-"


@dataclass
class AlarmLine:
    ref: str
    title: str
    expected: str
    outcome: str | None      # how it would end; none: with no verdict, or an undetermined one
    linked: bool
    result: str


@dataclass
class CaseLine:
    key: str
    why: str
    cases: list[str]         # more than one: Nexum did not put its alarms together
    result: str
    outcome: str | None = None
    confidence: int | None = None
    minutes: float | None = None
    apart: list[str] = field(default_factory=list)   # alarms of the attack the verdict does not link
    alarms: list[AlarmLine] = field(default_factory=list)
    error: str | None = None


async def start() -> tuple[str, int]:
    """The organization created and how many cases are being investigated."""
    organization, connector, who, _ = await ev.imported(CODE, cases=True)
    async with session_scope("tenant", organization.tenant_id) as db:
        alarms = sorted((await db.scalars(select(Alarm).where(Alarm.connector_id == connector.id))).all(), key=event_at)
        for alarm in alarms:  # as the scheduler does with new alarms, at once and in the order they happened
            await grouping.group(db, alarm.id)
            await db.execute(update(Alarm).where(Alarm.id == alarm.id).values(grouping_checked_at=inv_runs.now()))
            await db.flush()
        await db.commit()
        leads = list((await db.scalars(select(Case.lead_alarm_id).where(Case.organization_id == organization.id))).all())
        for lead in leads:
            try:
                await investigations.start(db, who, lead)
            except Conflict:  # the organization's investigations start on their own: this one already has
                continue
        await db.commit()
        queued = list((await db.scalars(select(AiRun.id).where(AiRun.organization_id == organization.id,
                                                               AiRun.status == "queued"))).all())
    for run_id in queued:
        await inv_runs.enqueue(run_id)
    emit("simulator.evaluation.started", alarms=len(alarms))
    return organization.name, len(leads)


def _judge(expected: str, outcome: str | None) -> str:
    if outcome is None:
        return ev.UNDECIDED
    right = outcome == "true_positive_malicious" if expected == "malicious" else outcome in ev.LEGITIMATE
    return ev.RIGHT if right else ev.WRONG


async def _own_outcomes(db: AsyncSession, lead: Alarm) -> dict[uuid.UUID, str | None]:
    """The outcome of each alarm investigated for the case; an alarm like another has that one's."""
    out: dict[uuid.UUID, str | None] = {}
    for g in (await analyses.groups(db, lead))[1:]:
        ids = [a.id for a in g.alarms]
        for run in await db.scalars(select(AiRun).where(AiRun.alarm_id.in_(ids), AiRun.trigger == analyses.TRIGGER,
                                                        AiRun.status == "succeeded").order_by(AiRun.created_at)):
            out.update(dict.fromkeys(ids, ((run.result or {}).get("verdict") or {}).get("outcome")))
    return out


async def _line(db: AsyncSession, key: str, why: str, alarms: list[Alarm], expected: dict[uuid.UUID, str]) -> CaseLine:
    ids = {a.case_id for a in alarms}
    found = [await db.get(Case, i) for i in ids if i]
    line = CaseLine(key, why, sorted(case_label(c) for c in found if c), ev.WAITING)
    if len(ids) != 1 or None in ids or not found[0]:
        line.result, line.error = ev.FAILED, "not_one_case"
        return line
    lead = next((a for a in alarms if a.id == found[0].lead_alarm_id), None)
    run = await db.scalar(select(AiRun).where(AiRun.alarm_id == lead.id, AiRun.trigger != analyses.TRIGGER)
                          .order_by(AiRun.created_at).limit(1)) if lead else None
    if run is None or run.status in ("queued", "running"):
        return line
    verdict: dict[str, Any] = (run.result or {}).get("verdict") or {}
    if run.status != "succeeded" or not verdict:
        line.result, line.error = ev.FAILED, run.error_code
        return line
    line.outcome, line.confidence = verdict.get("outcome"), round((verdict.get("confidence") or 0) * 100)
    if run.finished_at:  # from the request: the investigations of the other alarms are part of it
        line.minutes = round((run.finished_at - run.created_at) / timedelta(minutes=1), 1)
    linked = {lead.id, *(uuid.UUID(x["alarm_id"]) for x in (verdict.get("chain") or {}).get("alarms") or [])}
    own = await _own_outcomes(db, lead)
    for a in sorted(alarms, key=event_at):
        outcome = line.outcome if a.id in linked else own.get(a.id)
        line.alarms.append(AlarmLine(a.external_ref or "", a.title, expected[a.id], outcome, a.id in linked,
                                     _judge(expected[a.id], outcome)))
    attack = [x for x in line.alarms if x.expected == "malicious"]
    line.apart = [x.ref for x in attack if not x.linked] if any(x.linked for x in attack) else []
    results = {x.result for x in line.alarms}
    line.result = (ev.WRONG if ev.WRONG in results or line.apart else ev.UNDECIDED if ev.UNDECIDED in results else ev.RIGHT)
    return line


async def report() -> tuple[str, str, list[CaseLine]]:
    """The latest evaluation of the cases: its organization, the models used and a line for each case."""
    organization, connector = await ev.latest(CODE)
    truth = {a["incident"]: a for a in await sim.call("GET", f"/_sim/evaluation/{connector.config['workspace_name']}")}
    async with session_scope("tenant", organization.tenant_id) as db:
        alarms = [a for a in (await db.scalars(select(Alarm).where(Alarm.organization_id == organization.id)
                                               .order_by(Alarm.external_ref))).all() if a.external_id in truth]
        models = sorted({m for m in await db.scalars(select(AiRun.model).where(AiRun.organization_id == organization.id)) if m})
        groups: dict[str, list[Alarm]] = {}
        for a in alarms:
            groups.setdefault(truth[a.external_id]["case"], []).append(a)
        lines = [await _line(db, key, truth[of[0].external_id]["why"], of, {a.id: truth[a.external_id]["expected"] for a in of})
                 for key, of in groups.items()]
    return organization.name, ", ".join(models), lines


__all__ = ["start", "report"]
