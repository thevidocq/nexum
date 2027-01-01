"""Load, inspect and remove simulated tenants.

`load` asks the simulator for the scenario, starts it, and creates in one transaction: a simulated
tenant, its organizations, three users (tenant admin, SOC lead, analyst) and one simulated connector per
source. The connectors then run like any other, against the simulator. `reset` stops the scenario and
deletes every simulated tenant with all its data; tenants that are not simulated are never touched.
"""

import json
import math
import secrets
import string
import uuid
from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.connectors import registry
from app.core import crypto, security
from app.core.config import get_settings
from app.core.db import session_scope
from app.core.logging import emit
from app.models import Alarm, Connector, Organization, Tenant, User
from app.services import audit, connectors, tenancy
from app.services.context import Actor, system_actor

ROLES = (("admin", "tenant_admin", "Demo Tenant Admin"), ("lead", "soc_lead", "Demo SOC Lead"),
         ("analyst", "analyst", "Demo Analyst"))


def simulated_settings(type_id: str, source_key: str) -> dict[str, Any]:
    """Settings of a simulated connector: the plugin's `simulator_key` names the scenario source; the values of its
    `simulator_placeholders` come next; the other required settings get placeholders the simulator ignores (a select
    its default or first option)."""
    plugin = registry.get(type_id)
    if plugin is None or not plugin.simulator_key:
        raise SimError(f"connector type '{type_id}' has no simulator emulation")
    out: dict[str, Any] = {}
    special = plugin.simulator_placeholders() if plugin.simulator_placeholders else {}
    for f in plugin.fields:
        if f.name in special and f.name != plugin.simulator_key:
            out[f.name] = special[f.name]
            continue
        if f.name == plugin.simulator_key:
            out[f.name] = source_key
        elif f.kind == "select":
            out[f.name] = f.default if f.default is not None else f.options[0]
        elif f.required:
            out[f.name] = "https://simulator.invalid" if f.name.endswith("_url") else "simulator"
    return out


class SimError(Exception):
    pass


def source_key(connector: Connector) -> str:
    """The source of the scenario that a simulated connector reads."""
    plugin = registry.get(connector.type)
    if plugin is None or not plugin.simulator_key:
        return ""
    secrets = json.loads(crypto.decrypt(connector.secrets_enc)) if connector.secrets_enc else {}  # Splunk's is its token
    return str({**(connector.config or {}), **secrets}.get(plugin.simulator_key, ""))


def lookback_hours(scenario: dict[str, Any]) -> int:
    """How far back a source is read the first time: all the history of the scenario."""
    return min(720, math.ceil(float(scenario["backlog_hours"])) + 1)


# Transport for the calls to the simulator; tests point it at the simulator app in process.
transport: httpx.AsyncBaseTransport | None = None


@dataclass
class Credentials:
    email: str
    role: str
    password: str


@dataclass
class LoadResult:
    tenant: str
    organizations: int
    connectors: int
    users: list[Credentials]


def _require_enabled() -> str:
    settings = get_settings()
    if not settings.simulator_enabled:
        raise SimError("The source simulator is off: set NEXUM_SIMULATOR_ENABLED=true in .env and recreate "
                       "the api, worker and scheduler containers (see docs/SIMULATOR.md).")
    return settings.simulator_url.rstrip("/")


async def call(method: str, path: str, **kwargs: Any) -> Any:
    base = _require_enabled()
    try:
        async with httpx.AsyncClient(timeout=15, transport=transport) as client:
            resp = await client.request(method, f"{base}{path}", **kwargs)
    except httpx.HTTPError as exc:
        raise SimError(f"The simulator at {base} cannot be reached ({type(exc).__name__}). Start it with "
                       "`docker compose --profile sim up -d simulator`.") from exc
    body = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
    if resp.status_code >= 400:
        raise SimError(body.get("error") or f"simulator answered HTTP {resp.status_code}")
    return body


async def scenarios() -> list[dict[str, Any]]:
    return await call("GET", "/_sim/scenarios")


def _password() -> str:
    alphabet = string.ascii_letters + string.digits
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(16))
        if security.password_problem(pw) is None:
            return pw


async def load(name: str, language: str = "en") -> LoadResult:
    scenario = await call("GET", f"/_sim/scenarios/{name}")
    status = await call("GET", "/_sim/status")
    if status.get("running"):
        raise SimError(f"Scenario '{status['running']}' is already running. Run `sim reset` first.")
    async with session_scope("platform") as db:
        if await db.scalar(select(func.count()).select_from(Tenant).where(Tenant.simulated.is_(True))):
            raise SimError("A simulated tenant already exists. Run `sim reset` first.")

    await call("POST", "/_sim/start", json={"scenario": name})
    try:
        return await _create(scenario, language)
    except Exception:
        await call("POST", "/_sim/stop")
        raise


async def add_organization(db: AsyncSession, actor: Actor, tenant_id: uuid.UUID, organization: dict[str, Any]) -> Organization:
    return await tenancy.create_organization(db, actor, tenant_id, name=organization["name"], code=organization["code"],
                                             description="Simulated organization")


async def add_source(db: AsyncSession, actor: Actor, tenant_id: uuid.UUID, organization_id: uuid.UUID, source: dict[str, Any],
                     lookback: int) -> None:
    """The simulated connector of a source of the scenario."""
    await connectors.create(
        db, actor, tenant_id, type=source["type"], organization_id=organization_id, name=source["name"],
        settings=simulated_settings(source["type"], source["key"]), poll_interval_s=60, min_severity="low",
        severity_map=None, import_closed=False, initial_lookback_hours=lookback, enabled=True, simulated=True)


async def _create(scenario: dict[str, Any], language: str) -> LoadResult:
    actor = system_actor()
    slug = f"sim-{scenario['name']}"[:40]
    creds: list[Credentials] = []
    async with session_scope("platform") as db:
        tenant = await tenancy.create_tenant(db, actor, name=f"Simulation – {scenario['name']}", slug=slug,
                                             default_language=language)
        tenant.simulated = True
        organization_ids: dict[str, uuid.UUID] = {}
        for c in scenario["organizations"]:
            organization = await add_organization(db, actor, tenant.id, c)
            organization_ids[c["code"]] = organization.id
        for local, role, display in ROLES:
            email = f"{local}@{slug}.local"
            password = _password()
            user = User(tenant_id=tenant.id, email=email, display_name=display, role=role, status="active",
                        language=language, all_organizations=True, password_hash=security.hash_password(password),
                        mfa_required=False)
            db.add(user)
            await db.flush()
            await audit.record(db, actor, "user.invited", tenant_id=tenant.id, target_type="user", target_id=user.id,
                               target_label=email, changes={"role": role, "created_by": "simulator"})
            creds.append(Credentials(email, role, password))
        lookback = lookback_hours(scenario)
        for s in scenario["sources"]:
            await add_source(db, actor, tenant.id, organization_ids[s["organization"]], s, lookback)
        await audit.record(db, actor, "simulator.loaded", tenant_id=None, target_type="tenant", target_id=tenant.id,
                           target_label=tenant.name, changes={"scenario": scenario["name"],
                                                              "organizations": len(organization_ids),
                                                              "connectors": len(scenario["sources"])})
        await db.commit()
    emit("simulator.loaded", scenario=scenario["name"], tenant=slug, connectors=len(scenario["sources"]))
    return LoadResult(f"Simulation – {scenario['name']}", len(organization_ids), len(scenario["sources"]), creds)


async def status() -> dict[str, Any]:
    sim = await call("GET", "/_sim/status")
    async with session_scope("platform") as db:
        tenants = (await db.execute(select(Tenant.id, Tenant.name).where(Tenant.simulated.is_(True)))).all()
        out = []
        for tid, tname in tenants:
            rows = (await db.execute(
                select(Connector.name, func.count(Alarm.id))
                .outerjoin(Alarm, Alarm.connector_id == Connector.id)
                .where(Connector.tenant_id == tid).group_by(Connector.name).order_by(Connector.name))).all()
            out.append({"tenant": tname, "alarms_by_connector": {n: c for n, c in rows}})
    return {"simulator": sim, "nexum": out}


@dataclass
class ResetResult:
    tenants: list[str]
    simulator_problem: str | None  # the scenario could not be stopped (simulator unreachable)


async def reset() -> ResetResult:
    """Stop the scenario and delete every simulated tenant with all its data."""
    _require_enabled()
    problem = None
    try:
        await call("POST", "/_sim/stop")
    except SimError as exc:
        problem = str(exc)
    async with session_scope("platform") as db:
        tenants = (await db.execute(select(Tenant.id, Tenant.name).where(Tenant.simulated.is_(True)))).all()
    if not tenants:
        return ResetResult([], problem)
    # The application role cannot delete journal entries or audit records (append-only by design):
    # removing a simulated tenant is done with the owner role, in one transaction.
    engine = create_async_engine(get_settings().migration_database_url, pool_size=1)
    try:
        async with engine.begin() as conn:
            for tid, _ in tenants:
                params = {"t": tid}
                await conn.execute(text("DELETE FROM alarms WHERE tenant_id = :t"), params)
                await conn.execute(text("DELETE FROM connectors WHERE tenant_id = :t"), params)
                await conn.execute(text("DELETE FROM audit_log WHERE tenant_id = :t"), params)
                await conn.execute(text("DELETE FROM platform_events WHERE tenant_id = :t"), params)
                await conn.execute(text("DELETE FROM tenants WHERE id = :t AND simulated"), params)
    finally:
        await engine.dispose()
    names = [n for _, n in tenants]
    async with session_scope("platform") as db:
        for tid, tname in tenants:
            await audit.record(db, system_actor(), "simulator.reset", tenant_id=None, target_type="tenant",
                               target_id=tid, target_label=tname)
        await db.commit()
    emit("simulator.reset", tenants=len(names))
    return ResetResult(names, problem)
