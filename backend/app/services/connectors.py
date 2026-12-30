"""Connector management: create, update, test, delete; configuration validated against the plugin's fields.

Secrets are encrypted at rest and write-only: the API reports which secrets are set, never their value.
"""

import json
import re
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import exists, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors import registry
from app.connectors.base import ConnectorType
from app.connectors.factory import build_connector
from app.connectors.http import ODD_CONTENT, ConnectorError, ErrorReport, SourceHttp, new_client, odd_content
from app.core import crypto
from app.core.errors import Conflict, Invalid, NotFound
from app.models import Alarm, Connector, ConnectorRun, ConnectorState, Organization
from app.models import ConnectorError as ConnectorErrorRow
from app.models.connectors import SEVERITIES
from app.services import audit, working
from app.services.context import Actor

NAME_MAX = 60


def plugin_for(type_id: str) -> ConnectorType:
    plugin = registry.get(type_id)
    if plugin is None:
        raise Invalid("unknown_connector_type", f"Unknown connector type '{type_id}'.")
    return plugin


def validate_settings(plugin: ConnectorType, values: dict[str, Any], *, creating: bool,
                      secrets_set: set[str]) -> tuple[dict[str, Any], dict[str, str]]:
    """Split into (config, secrets) and check them. On update, an empty secret keeps the stored one."""
    fields = {f.name: f for f in plugin.fields}
    unknown = sorted(set(values) - set(fields))
    if unknown:
        raise Invalid("unknown_setting", "Unknown settings.", fields=unknown)
    config: dict[str, Any] = {}
    secrets: dict[str, str] = {}
    for name, spec in fields.items():
        value = values.get(name, spec.default)
        if isinstance(value, str):
            value = value.strip()
        if value in (None, ""):
            if spec.required and not (spec.kind == "secret" and not creating and name in secrets_set):
                raise Invalid("setting_required", "Required setting is missing.", field=name)
            continue
        if spec.kind == "select" and value not in spec.options:
            raise Invalid("invalid_setting", "Value not allowed.", field=name)
        if spec.kind in ("text", "secret", "select") and (not isinstance(value, str) or len(value) > spec.max_length):
            raise Invalid("invalid_setting", "Value not valid.", field=name)
        if spec.pattern and not re.fullmatch(spec.pattern, value):
            raise Invalid("invalid_setting", "Value not valid.", field=name)
        if spec.kind == "number" and not isinstance(value, int | float):
            raise Invalid("invalid_setting", "Value not valid.", field=name)
        if spec.kind == "bool" and not isinstance(value, bool):
            raise Invalid("invalid_setting", "Value not valid.", field=name)
        (secrets if spec.kind == "secret" else config)[name] = value
    return config, secrets


def validate_severity_map(plugin: ConnectorType, mapping: dict[str, str] | None) -> dict[str, str]:
    mapping = mapping or {}
    for k, v in mapping.items():
        if k not in plugin.source_severities or v not in SEVERITIES:
            raise Invalid("invalid_severity_map", "Severity mapping not valid.", source=k)
    return {**plugin.default_severity_map, **mapping}


def secret_names(c: Connector) -> list[str]:
    if not c.secrets_enc:
        return []
    return sorted(json.loads(crypto.decrypt(c.secrets_enc)))


def secret_hints(c: Connector) -> dict[str, str]:
    """Each stored secret, masked (crypto.hint): shown in the form so a set secret never looks empty."""
    if not c.secrets_enc:
        return {}
    return {k: crypto.hint(str(v)) for k, v in sorted(json.loads(crypto.decrypt(c.secrets_enc)).items())}


def _snapshot(c: Connector) -> dict[str, Any]:
    return {"name": c.name, "organization_id": str(c.organization_id), "enabled": c.enabled, "config": c.config,
            "poll_interval_s": c.poll_interval_s, "min_severity": c.min_severity, "severity_map": c.severity_map,
            "import_closed": c.import_closed, "initial_lookback_hours": c.initial_lookback_hours,
            "simulated": c.simulated}


async def list_connectors(db: AsyncSession, tenant_id: uuid.UUID, scope: frozenset[uuid.UUID] | None = None
                          ) -> list[tuple[Connector, ConnectorState | None, str]]:
    """Connectors of the tenant; with an organization scope, only those of the organizations in it."""
    q = (select(Connector, ConnectorState, Organization.name)
         .outerjoin(ConnectorState, ConnectorState.connector_id == Connector.id)
         .join(Organization, Organization.id == Connector.organization_id)
         .where(Connector.tenant_id == tenant_id))
    if scope is not None:
        q = q.where(Connector.organization_id.in_(scope))
    rows = (await db.execute(q.order_by(func.lower(Connector.name)))).all()
    return [(c, st, cn) for c, st, cn in rows]


async def get_connector(db: AsyncSession, tenant_id: uuid.UUID, connector_id: uuid.UUID,
                        scope: frozenset[uuid.UUID] | None = None) -> Connector:
    """One connector; outside the caller's organization scope it looks absent."""
    c = await db.scalar(select(Connector).where(Connector.id == connector_id, Connector.tenant_id == tenant_id))
    if c is None or (scope is not None and c.organization_id not in scope):
        raise NotFound("connector_not_found", "Connector not found.")
    return c


async def _check_organization(db: AsyncSession, tenant_id: uuid.UUID, organization_id: uuid.UUID) -> None:
    found = await db.scalar(select(Organization.id).where(Organization.id == organization_id,
                                                          Organization.tenant_id == tenant_id))
    if found is None:
        raise Invalid("unknown_organization", "One or more organizations do not exist.")


async def create(db: AsyncSession, actor: Actor, tenant_id: uuid.UUID, *, type: str, organization_id: uuid.UUID,
                 name: str, settings: dict[str, Any], poll_interval_s: int, min_severity: str,
                 severity_map: dict[str, str] | None, import_closed: bool, initial_lookback_hours: int,
                 enabled: bool, simulated: bool = False) -> Connector:
    plugin = plugin_for(type)
    await _check_organization(db, tenant_id, organization_id)
    config, secrets = validate_settings(plugin, settings, creating=True, secrets_set=set())
    c = Connector(tenant_id=tenant_id, organization_id=organization_id, type=type, name=name.strip()[:NAME_MAX],
                  enabled=enabled, config=config, secrets_enc=crypto.encrypt(json.dumps(secrets)) if secrets else None,
                  poll_interval_s=poll_interval_s, min_severity=min_severity,
                  severity_map=validate_severity_map(plugin, severity_map), import_closed=import_closed,
                  initial_lookback_hours=initial_lookback_hours, simulated=simulated)
    db.add(c)
    try:
        await db.flush()
    except IntegrityError as exc:
        raise Conflict("connector_exists", "A connector with this name already exists.") from exc
    db.add(ConnectorState(connector_id=c.id, tenant_id=tenant_id, health="unknown" if enabled else "disabled"))
    await audit.record(db, actor, "connector.created", tenant_id=tenant_id, target_type="connector", target_id=c.id,
                       target_label=c.name, changes={**_snapshot(c), "secrets": "[SET]" if secrets else None})
    return c


async def update_connector(db: AsyncSession, actor: Actor, tenant_id: uuid.UUID, connector_id: uuid.UUID, *,
                           version: int, settings: dict[str, Any] | None = None, **changes: Any) -> Connector:
    c = await get_connector(db, tenant_id, connector_id)
    plugin = plugin_for(c.type)
    before = _snapshot(c)
    values = {k: v for k, v in changes.items() if v is not None}
    if "name" in values:
        values["name"] = values["name"].strip()[:NAME_MAX]
    if "organization_id" in values:
        await _check_organization(db, tenant_id, values["organization_id"])
        if values["organization_id"] != c.organization_id and await db.scalar(
                select(exists().where(Alarm.connector_id == c.id))):
            raise Conflict("connector_has_alarms", "The organization cannot change: the connector already has alarms.")
    if "severity_map" in values:
        values["severity_map"] = validate_severity_map(plugin, values["severity_map"])
    secrets_changed = False
    if settings is not None:
        stored = json.loads(crypto.decrypt(c.secrets_enc)) if c.secrets_enc else {}
        config, new_secrets = validate_settings(plugin, settings, creating=False, secrets_set=set(stored))
        # A stored credential only goes where it was entered for: a new address needs the secrets again.
        moved = [f.name for f in plugin.fields if f.binds_secrets and config.get(f.name) != (c.config or {}).get(f.name)]
        secret_names = {f.name for f in plugin.fields if f.kind == "secret"}
        if moved and stored and not secret_names <= set(new_secrets):
            raise Invalid("connector_credentials_again", "Enter the credentials again for the new address.",
                          field=moved[0])
        values["config"] = config
        if new_secrets:
            secrets_changed = True
            values["secrets_enc"] = crypto.encrypt(json.dumps({**stored, **new_secrets}))
    try:
        res = await db.execute(update(Connector).where(Connector.id == c.id, Connector.version == version)
                               .values(**values, version=Connector.version + 1))
    except IntegrityError as exc:
        raise Conflict("connector_exists", "A connector with this name already exists.") from exc
    if res.rowcount != 1:
        raise Conflict("version_conflict", "This connector was changed by someone else. Reload and try again.")
    await db.refresh(c)
    diff = audit.diff(before, _snapshot(c))
    if secrets_changed:
        diff["secrets"] = "[CHANGED]"
    if "initial_lookback_hours" in diff:  # nothing read yet: the first run starts from the new value
        await db.execute(update(ConnectorState).where(ConnectorState.connector_id == c.id, ConnectorState.cursor.is_(None))
                         .values(read_from=None))
    if "enabled" in diff:
        await db.execute(update(ConnectorState).where(ConnectorState.connector_id == c.id).values(
            health="unknown" if c.enabled else "disabled", consecutive_failures=0, circuit_open_until=None))
        if not c.enabled:
            await working.end_problems(db, Connector.id == c.id)
        await audit.record(db, actor, "connector.enabled" if c.enabled else "connector.disabled", tenant_id=tenant_id,
                           target_type="connector", target_id=c.id, target_label=c.name)
    rest = {k: v for k, v in diff.items() if k != "enabled"}
    if rest:
        await audit.record(db, actor, "connector.updated", tenant_id=tenant_id, target_type="connector",
                           target_id=c.id, target_label=c.name, changes=rest)
    return c


async def delete_connector(db: AsyncSession, actor: Actor, tenant_id: uuid.UUID, connector_id: uuid.UUID) -> None:
    c = await get_connector(db, tenant_id, connector_id)
    if await db.scalar(select(exists().where(Alarm.connector_id == c.id))):
        raise Conflict("connector_has_alarms", "The connector has alarms: disable it instead of deleting it.")
    await audit.record(db, actor, "connector.deleted", tenant_id=tenant_id, target_type="connector", target_id=c.id,
                       target_label=c.name, changes=_snapshot(c))
    await working.end_problems(db, Connector.id == c.id)
    await db.delete(c)
    try:
        await db.flush()
    except IntegrityError as exc:  # its first alarms were being imported
        raise Conflict("connector_has_alarms", "The connector has alarms: disable it instead of deleting it.") from exc


async def test_connector(db: AsyncSession, actor: Actor, tenant_id: uuid.UUID, connector_id: uuid.UUID,
                         transport=None) -> ConnectorRun:
    """Call the source with the stored settings. Recorded as a run of kind 'test' with its errors."""
    c = await get_connector(db, tenant_id, connector_id)
    run = ConnectorRun(tenant_id=tenant_id, connector_id=c.id, kind="test", status="running",
                       started_at=datetime.now(UTC))
    db.add(run)
    await db.flush()
    errors: list[ErrorReport] = []

    async def on_error(r: ErrorReport) -> None:
        errors.append(r)

    client = new_client(transport)
    http = SourceHttp(client=client, on_error=on_error, max_attempts=2)
    started = time.perf_counter()
    failure: ConnectorError | None = None
    try:
        _, source = build_connector(c, http)
        await source.test()
    except ConnectorError as exc:
        failure = exc
    except ODD_CONTENT as exc:
        failure = odd_content(exc)
    finally:
        await client.aclose()
    for r in errors:
        db.add(ConnectorErrorRow(tenant_id=tenant_id, run_id=run.id, connector_id=c.id, operation=r.operation,
                                 endpoint=r.endpoint, http_status=r.http_status, vendor_code=r.vendor_code,
                                 error_code=r.error_code, attempt=r.attempt, will_retry=r.will_retry,
                                 message=r.message[:500]))
    run.status = "failed" if failure else "succeeded"
    run.finished_at = datetime.now(UTC)
    run.duration_ms = int((time.perf_counter() - started) * 1000)
    run.http_calls = http.stats.calls
    run.error_code = failure.code if failure else None
    run.error_message = failure.message[:500] if failure else None
    await audit.record(db, actor, "connector.test.failed" if failure else "connector.test.succeeded",
                       tenant_id=tenant_id, target_type="connector", target_id=c.id, target_label=c.name,
                       outcome="failed" if failure else "succeeded",
                       changes={"error_code": failure.code, "http_status": failure.http_status,
                                "vendor_code": failure.vendor_code} if failure else None)
    return run
