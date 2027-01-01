"""The connectors of the simulated tenant when it goes on with another scenario: those the new one has too stay as they are,
the others are deleted, and what is missing (an organization, a connector) is created. An organization that the new scenario
does not have stays, without a source, with everything set up in it."""

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select

from app.core.db import session_scope
from app.models import Connector, Organization
from app.services import connectors
from app.services.context import system_actor
from app.sim import service as sim


@dataclass
class Change:
    keep: list[Connector] = field(default_factory=list)
    drop: list[Connector] = field(default_factory=list)
    add: list[dict[str, Any]] = field(default_factory=list)  # sources of the scenario


async def plan(scenario: dict[str, Any], sources: list[Connector]) -> Change:
    async with session_scope("platform") as db:
        codes = dict((await db.execute(select(Organization.id, Organization.code))).all())
    if len({c.tenant_id for c in sources}) != 1:
        raise sim.SimError("There is more than one simulated tenant: run `sim reset` and `sim load`.")
    if not {codes[c.organization_id] for c in sources} & {o["code"] for o in scenario["organizations"]}:
        raise sim.SimError(f"'{scenario['name']}' has none of the organizations of the simulated tenant: run `sim reset`, which "
                           "deletes the tenant with its settings, and `sim load`.")
    wanted = {(s["organization"], s["type"], s["key"]): s for s in scenario["sources"]}
    out = Change()
    for c in sources:
        known = wanted.pop((codes[c.organization_id], c.type, sim.source_key(c)), None)
        (out.keep if known else out.drop).append(c)
    out.add = list(wanted.values())
    return out


async def apply(change: Change, scenario: dict[str, Any]) -> None:
    """After the alarms are deleted: a connector with alarms cannot be."""
    if not change.drop and not change.add:
        return
    tenant_id, actor = (change.keep + change.drop)[0].tenant_id, system_actor()
    async with session_scope("platform") as db:
        for c in change.drop:
            await connectors.delete_connector(db, actor, tenant_id, c.id)
        await db.flush()
        ids = dict((await db.execute(select(Organization.code, Organization.id).where(
            Organization.tenant_id == tenant_id))).all())
        for o in scenario["organizations"]:
            if o["code"] not in ids:
                ids[o["code"]] = (await sim.add_organization(db, actor, tenant_id, o)).id
        for s in change.add:
            await sim.add_source(db, actor, tenant_id, ids[s["organization"]], s, sim.lookback_hours(scenario))
        await db.commit()
