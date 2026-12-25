"""`sim clear`: the simulated tenant starts again from recent alarms, and keeps everything a person set up.

Deleted: the alarms of the simulated connectors with what hangs from them (journal, investigations, verdicts, updates to
the source) and the cases left without alarms. Kept: tenant, organizations, users, connectors, integrations, models,
prompts, guardrails, settings, audit records; and the evaluations, which `eval remove` deletes. Each source is then
read again from its first import's hours back."""

import asyncio
import secrets
import uuid
from dataclasses import dataclass

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.logging import emit
from app.core.redis import get_redis
from app.ingestion import queue
from app.models import AiRun, Alarm, Connector, Organization, Tenant
from app.services import audit
from app.services.context import system_actor
from app.sim import evaluation
from app.sim import service as sim

IMPORT_WAIT_S = 60  # for an import already running to end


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
                   ~(Organization.code.startswith(evaluation.CODE)
                     & (func.coalesce(Organization.description, "") == evaluation.MARK))))).all())


async def _running(ids: list[uuid.UUID]) -> int:
    async with session_scope("platform") as db:
        return await db.scalar(select(func.count(AiRun.id)).join(Alarm, Alarm.id == AiRun.alarm_id).where(
            Alarm.connector_id.in_(ids), AiRun.status.in_(("queued", "running")))) or 0


async def _hold(ids: list[uuid.UUID], name: str, held: list[str]) -> None:
    """Take the import lock of every connector (the workers' own): an import under way would store its old cursor."""
    r = get_redis()
    for cid in ids:
        key = queue.lock_key(cid)
        for _ in range(IMPORT_WAIT_S):
            if await r.set(key, name, nx=True, ex=queue.LOCK_TTL):
                held.append(key)
                break
            await asyncio.sleep(1)
        else:
            raise sim.SimError("An import is still running: try again in a minute.")


async def _delete(sources: list[Connector]) -> tuple[int, int]:
    """With the owner role, in one transaction: the application role cannot delete journal entries."""
    params = {"c": [c.id for c in sources], "o": list({c.organization_id for c in sources})}
    engine = create_async_engine(get_settings().migration_database_url, pool_size=1)
    try:
        async with engine.begin() as conn:
            alarms = await conn.execute(text("DELETE FROM alarms WHERE connector_id = ANY(:c)"), {"c": params["c"]})
            cases = await conn.execute(text(
                "DELETE FROM cases WHERE organization_id = ANY(:o) "
                "AND NOT EXISTS (SELECT 1 FROM alarms WHERE alarms.case_id = cases.id)"), {"o": params["o"]})
            await conn.execute(text("UPDATE connector_state SET cursor = NULL WHERE connector_id = ANY(:c)"),
                               {"c": params["c"]})
            return alarms.rowcount, cases.rowcount
    finally:
        await engine.dispose()


async def clear() -> ClearResult:
    if not (await sim.call("GET", "/_sim/status")).get("running"):
        raise sim.SimError("No scenario is running: the alarms would not come back. Run `sim load` (docs/SIMULATOR.md).")
    sources = await _sources()
    if not sources:
        raise sim.SimError("No simulated tenant: run `sim load` first (see docs/SIMULATOR.md).")
    ids, name, held = [c.id for c in sources], f"sim-clear-{secrets.token_hex(4)}", []
    try:
        await _hold(ids, name, held)
        if n := await _running(ids):
            raise sim.SimError(f"{n} investigations are queued or running: wait for them, or stop them, and try again.")
        alarms, cases = await _delete(sources)
    finally:
        for key in held:
            await get_redis().delete(key)
    async with session_scope("platform") as db:
        for tid in {c.tenant_id for c in sources}:
            await audit.record(db, system_actor(), "simulator.cleared", tenant_id=tid, target_type="tenant", target_id=tid,
                               target_label=await db.scalar(select(Tenant.name).where(Tenant.id == tid)),
                               changes={"alarms": alarms, "cases": cases})
        await db.commit()
    emit("simulator.cleared", alarms=alarms, cases=cases, connectors=len(sources))
    return ClearResult(alarms, cases, len(sources))
