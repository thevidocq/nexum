"""`sim clear`: the simulated tenant starts again from recent alarms, and keeps everything a person set up.

`sim switch <scenario>` does the same and goes on with another scenario that has the same organizations and sources.

Deleted: the alarms of the simulated connectors with what hangs from them (journal, investigations, verdicts, updates to
the source) and the cases left without alarms. Kept: tenant, organizations, users, connectors, integrations, models,
prompts, guardrails, settings, audit records; and the evaluations, which `eval remove` deletes. Each source is then
read again from its first import's hours back."""

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.logging import emit
from app.ingestion.hold import ImportRunning, imports_held
from app.models import AiRun, Alarm, Connector, Organization, Tenant
from app.services import audit
from app.services.context import system_actor
from app.sim import evaluation
from app.sim import service as sim

IMPORT_WAIT_S = 60  # for the imports already running to end


@dataclass
class ClearResult:
    alarms: int
    cases: int
    sources: int


async def _sources() -> list[Connector]:
    """The simulated connectors of the simulated tenants, without those of the evaluations."""
    async with session_scope("platform") as db:
        return list((await db.scalars(
            select(Connector).join(Tenant, Tenant.id == Connector.tenant_id)
            .join(Organization, Organization.id == Connector.organization_id)
            .where(Tenant.simulated.is_(True), Connector.simulated.is_(True),
                   # Of the alarms or of the cases: the mark says it, whatever the code.
                   func.coalesce(Organization.description, "") != evaluation.MARK))).all())


async def _running(ids: list[uuid.UUID]) -> int:
    async with session_scope("platform") as db:
        return await db.scalar(select(func.count(AiRun.id)).join(Alarm, Alarm.id == AiRun.alarm_id).where(
            Alarm.connector_id.in_(ids), AiRun.status.in_(("queued", "running")),
            AiRun.not_before.is_(None) | (AiRun.not_before <= func.now()))) or 0


async def _delete(sources: list[Connector], lookback_hours: int | None) -> tuple[int, int]:
    """`lookback_hours`: of the new scenario, how far back its sources are read.

    With the owner role, in one transaction: the application role cannot delete journal entries."""
    params = {"c": [c.id for c in sources], "o": list({c.organization_id for c in sources})}
    engine = create_async_engine(get_settings().migration_database_url, pool_size=1)
    try:
        async with engine.begin() as conn:
            alarms = await conn.execute(text("DELETE FROM alarms WHERE connector_id = ANY(:c)"), {"c": params["c"]})
            cases = await conn.execute(text(
                "DELETE FROM cases WHERE organization_id = ANY(:o) "
                "AND NOT EXISTS (SELECT 1 FROM alarms WHERE alarms.case_id = cases.id)"), {"o": params["o"]})
            await conn.execute(text("UPDATE connector_state SET cursor = NULL, read_from = NULL, purged = NULL "
                                    "WHERE connector_id = ANY(:c)"),
                               {"c": params["c"]})
            if lookback_hours is not None:
                await conn.execute(text("UPDATE connectors SET initial_lookback_hours = :h, version = version + 1 "
                                        "WHERE id = ANY(:c) AND initial_lookback_hours <> :h"),
                                   {"h": lookback_hours, "c": params["c"]})
            return alarms.rowcount, cases.rowcount
    finally:
        await engine.dispose()


async def _check_sources(scenario: dict[str, Any], sources: list[Connector]) -> None:
    """The simulated connectors read by name the sources of the scenario: the new one must have them all, and no other."""
    async with session_scope("platform") as db:
        codes = dict((await db.execute(select(Organization.id, Organization.code))).all())
    have = {(codes[c.organization_id], c.type, sim.source_key(c)) for c in sources}
    wanted = {(s["organization"], s["type"], s["key"]) for s in scenario["sources"]}
    if have != wanted:
        raise sim.SimError(f"'{scenario['name']}' has other organizations or sources than the simulated tenant: run "
                           "`sim reset`, which deletes the tenant with its settings, and `sim load`.")


async def _start_instead(running: str, name: str) -> None:
    await sim.call("POST", "/_sim/stop")
    try:
        await sim.call("POST", "/_sim/start", json={"scenario": name})
    except sim.SimError:
        await sim.call("POST", "/_sim/start", json={"scenario": running})
        raise


async def clear(scenario: str | None = None) -> ClearResult:
    """`scenario`: another one to go on with."""
    running = (await sim.call("GET", "/_sim/status")).get("running")
    if not running:
        raise sim.SimError("No scenario is running: the alarms would not come back. Run `sim load` (docs/SIMULATOR.md).")
    sources = await _sources()
    if not sources:
        raise sim.SimError("No simulated tenant: run `sim load` first (see docs/SIMULATOR.md).")
    ids = [c.id for c in sources]
    lookback = None
    if scenario:
        new = await sim.call("GET", f"/_sim/scenarios/{scenario}")
        await _check_sources(new, sources)
        lookback = sim.lookback_hours(new)
    try:
        async with imports_held(ids, IMPORT_WAIT_S):
            if n := await _running(ids):
                raise sim.SimError(f"{n} investigations are queued or running: wait for them, or stop them, and try again.")
            if scenario:
                await _start_instead(running, scenario)
            alarms, cases = await _delete(sources, lookback)
    except ImportRunning:
        raise sim.SimError("An import is still running: try again in a minute.") from None
    async with session_scope("platform") as db:
        for tid in {c.tenant_id for c in sources}:
            await audit.record(db, system_actor(), "simulator.cleared", tenant_id=tid, target_type="tenant", target_id=tid,
                               target_label=await db.scalar(select(Tenant.name).where(Tenant.id == tid)),
                               changes={"alarms": alarms, "cases": cases, **({"scenario": scenario} if scenario else {})})
        await db.commit()
    emit("simulator.cleared", alarms=alarms, cases=cases, connectors=len(sources))
    return ClearResult(alarms, cases, len(sources))
