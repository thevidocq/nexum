"""Managing an organization's integrations, and the plugins the Super Admin enables (ported from Mentis,
app/api/routes/integrations.py, same rules). Every change has its audit record in the same transaction."""

import ipaddress
import uuid
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import func, select
from sqlalchemy import update as sa_update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.contract import Connector
from app.core.errors import Conflict, Invalid, NotFound
from app.integrations import health, instances, registry, schema
from app.integrations.http import destination_problem
from app.models import Integration, Organization
from app.services import audit
from app.services.context import Actor
from app.services.tenancy import get_organization


def plugin_view(c: Connector, **extra: Any) -> dict[str, Any]:
    m = c.manifest
    return {"name": m.name, "label": m.label, "type": m.type, "vendor": m.vendor, "version": m.version,
            "description": m.description,
            "operations": [{"name": o.name, "label": o.label, "description": o.description, "returns": o.returns,
                            "params": {k: p.description for k, p in o.params.items()}} for o in c.operations],
            **extra}


async def view(db: AsyncSession, inst: Integration) -> dict[str, Any]:
    c = registry.get(inst.plugin)
    stored = instances.readable_secrets(inst)
    keys = schema.secret_keys(c) if c else set(stored)
    return {"id": inst.id, "plugin": inst.plugin, "product": c.manifest.label if c else inst.plugin,
            "type": c.manifest.type if c else None, "name": inst.name, "config": dict(inst.config or {}),
            "secrets_set": {k: bool(stored.get(k)) for k in sorted(keys)}, "enabled": inst.enabled,
            "available": await instances.usable_connector(db, inst.plugin) is not None,
            "version": inst.version, "updated_at": inst.updated_at}


def _label(org: Organization, inst: Integration) -> str:
    return f"{org.name} · {inst.name}"


async def _connector(db: AsyncSession, plugin: str) -> Connector:
    c = await instances.usable_connector(db, plugin)
    if c is None:
        raise Invalid("integration_type_disabled", "This integration type is not enabled. Ask a Super Admin.")
    return c


async def _address_problem(db: AsyncSession, origins: set[str]) -> str | None:
    """An address written as an IP (or localhost) that the integration could never call: refused when saved, not only
    at the first lookup. Names are checked when called (DNS can change)."""
    private = await instances.allow_private(db)
    for o in origins:
        u = urlsplit(o)
        host = (u.hostname or "").lower()
        if u.scheme == "http" and not private:
            return "Plain HTTP is refused: use https (or ask a Super Admin to allow private addresses)."
        if host == "localhost" or host.endswith(".localhost"):
            return "The address points to a local, link-local (cloud metadata) or reserved address."
        try:
            ipaddress.ip_address(host)
        except ValueError:
            continue
        problem = destination_problem(host, private)
        if problem:
            return f"The address points to {problem}."
    return None


def _origins(c: Connector, config: dict) -> set[str] | None:
    try:
        c.read_posts(config)  # validates the rest of the address (e.g. a tenant id in a token URL)
        return {o.lower() for o in c.origins(config)}
    except Exception:  # noqa: BLE001 - an address the plugin cannot read
        return None


async def _checked(db: AsyncSession, c: Connector, values: dict, stored: dict | None = None) -> tuple[dict, dict]:
    config, secrets, problem = schema.split(c, values, stored)
    if problem:
        raise Invalid("integration_invalid", problem)
    origins = _origins(c, config)
    if origins is None:
        raise Invalid("integration_invalid", "Check the address (or the tenant / region fields).")
    problem = await _address_problem(db, origins)
    if problem:
        raise Invalid("integration_invalid", problem)
    return config, secrets


# --- An organization's integrations ----------------------------------------------------------

async def list_for(db: AsyncSession, tenant_id: uuid.UUID, organization_id: uuid.UUID) -> dict[str, Any]:
    """The organization's integrations, and the types that can be added (enabled by the Super Admin)."""
    await get_organization(db, tenant_id, organization_id)
    on = await instances.enabled_plugins(db)
    rows = (await db.scalars(select(Integration).where(Integration.tenant_id == tenant_id,
                                                       Integration.organization_id == organization_id)
                             .order_by(Integration.name))).all()
    return {"plugins": [plugin_view(c, config_schema=schema.public_schema(c))
                        for n, c in registry.connectors().items() if n in on],
            "integrations": [await view(db, i) for i in rows]}


async def get(db: AsyncSession, tenant_id: uuid.UUID, organization_id: uuid.UUID,
              integration_id: uuid.UUID) -> tuple[Organization, Integration]:
    org = await get_organization(db, tenant_id, organization_id)
    inst = await db.scalar(select(Integration).where(Integration.id == integration_id, Integration.tenant_id == tenant_id,
                                                     Integration.organization_id == organization_id))
    if inst is None:  # another organization's id under this one: not found
        raise NotFound("integration_not_found", "Integration not found.")
    return org, inst


async def create(db: AsyncSession, actor: Actor, tenant_id: uuid.UUID, organization_id: uuid.UUID, *, plugin: str,
                 name: str, config: dict, enabled: bool = True) -> Integration:
    org = await get_organization(db, tenant_id, organization_id)
    c = await _connector(db, plugin)
    values, secrets = await _checked(db, c, config)
    inst = Integration(id=uuid.uuid4(), tenant_id=tenant_id, organization_id=org.id, plugin=plugin, name=name.strip(),
                       config=values, enabled=enabled)
    instances.store_secrets(inst, secrets)
    db.add(inst)
    try:
        await db.flush()
    except IntegrityError:
        raise Conflict("integration_name_taken", "This organization already has an integration with this name.") from None
    await audit.record(db, actor, "integration.created", tenant_id=tenant_id, target_type="integration",
                       target_id=inst.id, target_label=_label(org, inst), changes={"plugin": plugin, "name": inst.name})
    return inst


async def update(db: AsyncSession, actor: Actor, tenant_id: uuid.UUID, organization_id: uuid.UUID,
                 integration_id: uuid.UUID, *, version: int, name: str | None, config: dict | None,
                 enabled: bool | None) -> Integration:
    org, inst = await get(db, tenant_id, organization_id, integration_id)
    # The version is claimed first, conditionally (and the row locked): of two saves of one version, one wins.
    claimed = await db.execute(sa_update(Integration).where(Integration.id == inst.id, Integration.version == version)
                               .values(version=Integration.version + 1))
    if claimed.rowcount != 1:
        raise Conflict("version_conflict", "Changed by someone else. Reload and try again.")
    await db.refresh(inst)
    changed: list[str] = []
    if config is not None:
        c = await _connector(db, inst.plugin)
        stored = instances.readable_secrets(inst)
        values, secrets = await _checked(db, c, config, stored)
        # Stored secrets are bound to the address and to the fields that decide whose data they open (tenant id,
        # child CID, account, projects): changing either needs them again.
        resent = {k for k, v in config.items() if k in schema.secret_keys(c) and v}
        if schema.rebinds(c, inst.config or {}, values) and stored:
            secrets = {k: v for k, v in secrets.items() if k in resent}
            required = [k for k in (c.config_schema or {}).get("required", []) if k in schema.secret_keys(c)]
            if not resent or any(k not in secrets for k in required):
                raise Invalid("integration_credentials_again",
                              "The address or the account fields changed: enter the credentials again.")
        inst.config = values
        instances.store_secrets(inst, secrets)
        changed.append("config")
    if name is not None and name.strip() != inst.name:
        inst.name = name.strip()
        changed.append("name")
    if enabled is not None and enabled != inst.enabled:
        inst.enabled = enabled
        changed.append("enabled" if enabled else "disabled")
    try:
        await db.flush()
    except IntegrityError:
        raise Conflict("integration_name_taken", "This organization already has an integration with this name.") from None
    if {"config", "disabled"} & set(changed):
        await health.forgotten(db, inst)  # what failed was the earlier configuration; the next call says it again
    await audit.record(db, actor, "integration.updated", tenant_id=tenant_id, target_type="integration",
                       target_id=inst.id, target_label=_label(org, inst), changes={"changed": changed})
    return inst


async def delete(db: AsyncSession, actor: Actor, tenant_id: uuid.UUID, organization_id: uuid.UUID,
                 integration_id: uuid.UUID) -> None:
    org, inst = await get(db, tenant_id, organization_id, integration_id)
    await audit.record(db, actor, "integration.deleted", tenant_id=tenant_id, target_type="integration",
                       target_id=inst.id, target_label=_label(org, inst), changes={"plugin": inst.plugin})
    await health.forgotten(db, inst)
    await db.delete(inst)


async def test(db: AsyncSession, actor: Actor, tenant_id: uuid.UUID, organization_id: uuid.UUID,
               integration_id: uuid.UUID) -> dict[str, Any]:
    org, inst = await get(db, tenant_id, organization_id, integration_id)
    c = await _connector(db, inst.plugin)
    ok, detail = await instances.test(db, inst, c)
    await audit.record(db, actor, "integration.tested", tenant_id=tenant_id, outcome="succeeded" if ok else "failed",
                       target_type="integration", target_id=inst.id, target_label=_label(org, inst),
                       changes={"plugin": inst.plugin, "ok": ok})
    return {"ok": ok, "detail": detail}


async def try_lookup(db: AsyncSession, tenant_id: uuid.UUID, organization_id: uuid.UUID, integration_id: uuid.UUID,
                     operation: str, args: dict) -> dict[str, Any]:
    """*Try a lookup*: one read operation, to check the configuration and the field mapping."""
    _, inst = await get(db, tenant_id, organization_id, integration_id)
    c = await _connector(db, inst.plugin)
    if c.operation(operation) is None:
        raise Invalid("integration_unknown_operation", "Unknown operation.")
    try:
        records = await instances.run(db, inst, c, operation, args, purpose="try")
    except instances.IntegrationFailed as e:
        return {"ok": False, "detail": e.public, "code": e.code, "records": []}
    about = instances.notice(c, operation, args)
    return {"ok": True, "detail": f"{len(records)} found" + (f". {about}" if about else ""), "shortened": bool(about),
            "records": [instances.record_dict(r) for r in records]}


# --- Super Admin: plugins ---------------------------------------------------------------------

async def platform_view(db: AsyncSession) -> dict[str, Any]:
    value, version = await instances.setting(db)
    on = {n for n in value.get("enabled", []) if isinstance(n, str)}
    counts = dict((await db.execute(select(Integration.plugin, func.count()).group_by(Integration.plugin))).all())
    return {"plugins": [plugin_view(c, enabled=name in on, instances=counts.get(name, 0))
                        for name, c in registry.connectors().items()],
            "allow_private": value.get("allow_private") is True, "version": version}


async def save_platform(db: AsyncSession, actor: Actor, *, version: int, enabled: list[str],
                        allow_private: bool) -> None:
    installed = registry.connectors()
    unknown = [n for n in enabled if n not in installed]
    if unknown:
        raise Invalid("integration_not_installed", f"Not installed: {', '.join(unknown)[:200]}")
    before, _ = await instances.setting(db)
    after = {"enabled": sorted(set(enabled)), "allow_private": bool(allow_private)}
    await instances.save_setting(db, after, version)
    was = set(before.get("enabled", []))
    await audit.record(db, actor, "platform.integrations.changed", tenant_id=None, target_type="platform",
                       target_label="Integrations", changes={"enabled": sorted(set(enabled) - was),
                                                             "disabled": sorted(was - set(enabled)),
                                                             "allow_private": bool(allow_private)})
