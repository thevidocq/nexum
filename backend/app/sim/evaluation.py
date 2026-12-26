"""The evaluation of the investigations: simulated alarms whose truth is known, investigated by the real agent with
the organization's model, and their verdicts compared with it (docs/SIMULATOR.md, *Evaluation*).

`start` adds to the simulated tenant an organization of its own, with a source of the simulator beside the scenario,
imports its alarms and asks for their investigations; `report` compares; `remove` deletes these organizations."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import or_, select, text
from sqlalchemy.ext.asyncio import create_async_engine

from app.ai import runs as inv_runs
from app.ai import settings as ai_settings
from app.core.config import get_settings
from app.core.db import session_scope
from app.core.logging import emit
from app.ingestion import runner
from app.investigation import schema as source_schema
from app.investigation import service as investigations
from app.models import AiRun, Alarm, Connector, Organization, Tenant
from app.services import audit, connectors, tenancy
from app.services.context import Actor, system_actor
from app.sim import service as sim

CODE = "OMA-"  # of the evaluation's organizations: OMA- and the moment
MARK = "Evaluation of the investigations (simulated)"
LEGITIMATE = ("true_positive_authorized", "benign", "false_positive")
RIGHT, WRONG, UNDECIDED, FAILED, WAITING = "right", "wrong", "undecided", "failed", "waiting"


@dataclass
class Line:
    ref: str
    title: str
    expected: str
    why: str
    hard: bool
    result: str
    outcome: str | None = None
    confidence: int | None = None
    minutes: float | None = None
    answered: str = ""
    error: str | None = None


async def _tenant() -> Tenant:
    async with session_scope("platform") as db:
        tenant = await db.scalar(select(Tenant).where(Tenant.simulated.is_(True)).order_by(Tenant.created_at.desc()).limit(1))
    if tenant is None:
        raise sim.SimError("No simulated tenant: run `sim load` first (see docs/SIMULATOR.md).")
    return tenant


async def _organizations(tenant: Tenant, *codes: str) -> list[Organization]:
    async with session_scope("platform") as db:
        return list((await db.scalars(select(Organization).where(
            Organization.tenant_id == tenant.id, or_(*(Organization.code.startswith(c) for c in codes)),
            Organization.description == MARK)
            .order_by(Organization.created_at.desc()))).all())


async def imported(code: str, cases: bool = False) -> tuple[Organization, Connector, Actor, list[str]]:
    """A new organization of the simulated tenant with the evaluation's alarms imported; then who asks for the
    investigations, and the alarms to judge as the source calls them."""
    tenant, actor = await _tenant(), system_actor()
    source = await sim.call("POST", f"/_sim/evaluation{'?cases=true' if cases else ''}")
    stamp = datetime.now(UTC).strftime("%m%d-%H%M")
    async with session_scope("platform") as db:
        organization = await tenancy.create_organization(db, actor, tenant.id, name=f"{source['organization']} {stamp}",
                                                         code=f"{code}{stamp}", description=MARK)
        conf = await ai_settings.resolve(db, tenant.id, organization.id)
        if not conf.values["provider"]["provider_id"]:
            raise sim.SimError("The simulated tenant has no language model: choose one in its AI settings first.")
        connector = await connectors.create(
            db, actor, tenant.id, type="sentinel", organization_id=organization.id, name=f"{code}SENTINEL-{stamp}",
            settings=sim.simulated_settings("sentinel", source["key"]), poll_interval_s=3600, min_severity="low",
            severity_map=None, import_closed=False, initial_lookback_hours=24, enabled=True, simulated=True)
        await db.commit()
    if await source_schema.refresh(connector.id, transport=sim.transport) != "ok":
        raise sim.SimError("The tables of the evaluation's source could not be read: rebuild and restart the simulator.")
    await runner.run_fetch(connector.id, job_id="evaluation", transport=sim.transport)
    judged = [a["incident"] for a in await sim.call("GET", f"/_sim/evaluation/{source['key']}")]
    who = Actor(user_id=None, tenant_id=tenant.id, role="tenant_admin", label="evaluation", name="Evaluation")
    return organization, connector, who, judged


async def start() -> tuple[str, int, dict[str, str]]:
    """The organization created, how many investigations were asked for, and those refused, with their code."""
    organization, connector, who, judged = await imported(CODE)
    async with session_scope("tenant", organization.tenant_id) as db:
        ids = list((await db.scalars(select(Alarm.id).where(Alarm.connector_id == connector.id,
                                                              Alarm.external_id.in_(judged))
                                     .order_by(Alarm.external_ref))).all())
        started, refused = await investigations.start_many(db, who, ids)
        await db.commit()
    for run in started:
        await inv_runs.enqueue(run.id)
    emit("simulator.evaluation.started", alarms=len(ids))
    return organization.name, len(started), refused


def _line(alarm: Alarm, answer: dict[str, Any], run: AiRun | None) -> Line:
    out = Line(alarm.external_ref or "", alarm.title, answer["expected"], answer["why"], answer["hard"], WAITING)
    if run is None or run.status in ("queued", "running"):
        return out
    verdict: dict[str, Any] = (run.result or {}).get("verdict") or {}
    if run.status != "succeeded" or not verdict:
        out.result, out.error = FAILED, run.error_code
        return out
    out.outcome, out.confidence = verdict.get("outcome"), round((verdict.get("confidence") or 0) * 100)
    if run.started_at and run.finished_at:
        out.minutes = round((run.finished_at - run.started_at).total_seconds() / 60, 1)
    questions = verdict.get("questions") or []
    out.answered = f"{sum(q.get('status') in ('confirmed', 'ruled_out') for q in questions)}/{len(questions)}"
    if out.outcome is None:
        out.result = UNDECIDED
    else:
        attack = out.outcome == "true_positive_malicious"
        legitimate = out.outcome in LEGITIMATE
        out.result = RIGHT if (attack if answer["expected"] == "malicious" else legitimate) else WRONG
    return out


async def latest(code: str) -> tuple[Organization, Connector]:
    tenant = await _tenant()
    organizations = await _organizations(tenant, code)
    if not organizations:
        raise sim.SimError("No evaluation yet: run `eval start` (`eval start --cases` for the cases).")
    async with session_scope("tenant", tenant.id) as db:
        connector = await db.scalar(select(Connector).where(Connector.organization_id == organizations[0].id).limit(1))
    if connector is None:
        raise sim.SimError("The evaluation has no source: start it again.")
    return organizations[0], connector


async def report() -> tuple[str, str, list[Line]]:
    """The latest evaluation: its organization, the models used and a line for each alarm."""
    organization, connector = await latest(CODE)
    async with session_scope("tenant", organization.tenant_id) as db:
        alarms = list((await db.scalars(select(Alarm).where(Alarm.organization_id == organization.id)
                                        .order_by(Alarm.external_ref))).all())
        runs: dict[Any, AiRun] = {}
        for run in await db.scalars(select(AiRun).where(AiRun.organization_id == organization.id,
                                                        AiRun.kind == "investigation").order_by(AiRun.created_at)):
            runs.setdefault(run.alarm_id, run)  # the first one: a later one knows what an analyst said of it
    answers = {a["incident"]: a for a in await sim.call("GET", f"/_sim/evaluation/{connector.config['workspace_name']}")}
    models = ", ".join(sorted({r.model for r in runs.values() if r.model}))
    return organization.name, models, [_line(a, answers[a.external_id], runs.get(a.id)) for a in alarms
                                       if a.external_id in answers]


async def remove() -> int:
    """Delete the evaluations' organizations with their data. The audit records stay: they are one chain."""
    tenant = await _tenant()
    organizations = await _organizations(tenant, CODE, "COR-")  # of the alarms and of the cases
    engine = create_async_engine(get_settings().migration_database_url, pool_size=1)
    try:
        async with engine.begin() as conn:  # the application role cannot delete journal entries (as in sim reset)
            for o in organizations:
                for table in ("alarms", "connectors"):
                    await conn.execute(text(f"DELETE FROM {table} WHERE organization_id = :o"), {"o": o.id})  # noqa: S608
                await conn.execute(text("DELETE FROM organizations WHERE id = :o"), {"o": o.id})
    finally:
        await engine.dispose()
    async with session_scope("platform") as db:
        for o in organizations:
            await audit.record(db, system_actor(), "simulator.evaluation.removed", tenant_id=tenant.id,
                               target_type="organization", target_id=o.id, target_label=o.name)
        await db.commit()
    emit("simulator.evaluation.removed", organizations=len(organizations))
    return len(organizations)
