"""Purge: a tenant admin deletes all the alarms, or all the cases, of the tenant or of some of its organizations.

With the alarms go their journal, investigations, verdicts and updates not sent yet, and the cases, which would be left
empty. Cases alone: their alarms stay, in no case. Everything else stays: settings, organizations, users, connectors,
usage and audit records. The connectors keep their cursor, and the last alarms deleted, which the next run reads again, are
remembered: a deleted alarm comes back only if it changes in the source."""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import bindparam, func, select, text, update
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, NotFound
from app.ingestion.hold import ImportRunning, imports_held
from app.ingestion.runner import OVERLAP, moment
from app.models import AiRun, Alarm, Case, Connector, ConnectorState, Organization, Tenant
from app.services import audit
from app.services.context import Actor

IMPORT_WAIT_S = 15  # the request waits this long for the imports under way
TIMEOUT = "50s"     # below the proxy's: a deletion too long is undone, never half done


@dataclass
class OrganizationData:
    id: uuid.UUID
    name: str
    alarms: int
    cases: int


@dataclass
class Purged:
    alarms: int
    cases: int


async def counts(db: AsyncSession, tenant_id: uuid.UUID) -> list[OrganizationData]:
    def by_organization(model):  # noqa: ANN001, ANN202
        return (select(func.count(model.id)).where(model.organization_id == Organization.id)
                .correlate(Organization).scalar_subquery())
    rows = await db.execute(select(Organization.id, Organization.name, by_organization(Alarm), by_organization(Case))
                            .where(Organization.tenant_id == tenant_id).order_by(func.lower(Organization.name)))
    return [OrganizationData(*r) for r in rows]


async def _remember(db: AsyncSession, connectors: list[uuid.UUID]) -> None:
    """The alarms about to go that the next run of their source reads again (the last minutes before the cursor)."""
    for state in (await db.scalars(select(ConnectorState).where(ConnectorState.connector_id.in_(connectors),
                                                                ConnectorState.cursor.is_not(None)))).all():
        since = moment(state.cursor) - 2 * OVERLAP
        last = (await db.execute(select(Alarm.external_id, Alarm.source_updated_at).where(
            Alarm.connector_id == state.connector_id, Alarm.source_updated_at >= since))).all()
        await db.execute(update(ConnectorState).where(ConnectorState.connector_id == state.connector_id).values(
            purged={k: v for k, v in (state.purged or {}).items() if datetime.fromisoformat(v) >= since}
            | {ext: at.isoformat() for ext, at in last} or None))


async def purge(db: AsyncSession, actor: Actor, tenant_id: uuid.UUID, organization_ids: list[uuid.UUID] | None,
                *, alarms: bool) -> Purged:
    """`organization_ids` None: the whole tenant. `alarms` false: the cases only. Commits."""
    q = select(Organization.id, Organization.name).where(Organization.tenant_id == tenant_id)
    found = dict((await db.execute(q if organization_ids is None else q.where(Organization.id.in_(organization_ids)))).all())
    if organization_ids is not None and set(organization_ids) - set(found):
        raise NotFound("organization_not_found", "Organization not found.")
    ids = list(found)
    connectors = list((await db.scalars(select(Connector.id).where(Connector.organization_id.in_(ids)))).all())
    try:
        async with imports_held(connectors, IMPORT_WAIT_S):
            running = await db.scalar(select(func.count(AiRun.id)).where(
                AiRun.organization_id.in_(ids), AiRun.status == "running")) or 0
            if running:
                raise Conflict("purge_investigations_running", "Investigations are running: wait for them or stop them.",
                               running=running)
            if alarms:
                await _remember(db, connectors)
            await db.execute(text(f"SET LOCAL statement_timeout = '{TIMEOUT}'"))
            row = (await db.execute(text("SELECT alarms, cases FROM purge_organizations(:ids, :alarms)").bindparams(
                bindparam("ids", type_=ARRAY(UUID(as_uuid=True)))), {"ids": ids, "alarms": alarms})).one()
            await audit.record(
                db, actor, "data.purged", tenant_id=tenant_id, target_type="tenant", target_id=tenant_id,
                target_label=await db.scalar(select(Tenant.name).where(Tenant.id == tenant_id)),
                changes={"deleted": "alarms_and_cases" if alarms else "cases", "alarms": row.alarms, "cases": row.cases,
                         "organizations": "all" if organization_ids is None else sorted(found.values())})
            await db.commit()
    except ImportRunning:
        raise Conflict("purge_import_running", "An import is still running: try again in a minute.") from None
    return Purged(row.alarms, row.cases)
