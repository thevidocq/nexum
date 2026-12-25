"""What is turned off does not work on its own (docs/DESIGN.md, *Turned off*).

A source turned off is neither read, queried nor written to. An organization that is not active, or a tenant that is
suspended, imports nothing and starts nothing on its own; what an analyst asks for in an organization still runs.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import session_scope
from app.models import Connector, Organization, Tenant
from app.services import platform_events

SOURCE_OFF = "source_off"
SOURCE_OFF_TEXT = "The source is turned off in Nexum."


def organizations():
    """The organizations at work, for a query in the platform scope (`Column.in_(organizations())`)."""
    return (select(Organization.id).join(Tenant, Tenant.id == Organization.tenant_id)
            .where(Organization.active.is_(True), Tenant.status == "active"))


async def organization_works(organization_id: uuid.UUID) -> bool:
    async with session_scope("platform") as db:  # a tenant's own session does not see the tenant's row
        return await db.scalar(organizations().where(Organization.id == organization_id)) is not None


async def source_works(connector: Connector) -> bool:
    """It is read: turned on, in an organization at work."""
    return connector.enabled and await organization_works(connector.organization_id)


async def still_read(db: AsyncSession, connector_id: uuid.UUID) -> bool:
    """The same, as it is now: for a run that started before the source was turned off (platform scope)."""
    return await db.scalar(select(Connector.id).where(Connector.id == connector_id, Connector.enabled.is_(True),
                                                      Connector.organization_id.in_(organizations()))) is not None


async def end_problems(db: AsyncSession, *connectors) -> None:
    """The connectors of this condition stop: they are no longer a problem to look at."""
    for connector_id in (await db.scalars(select(Connector.id).where(*connectors))).all():
        for event in ("connector.state.changed", "source.update.failed"):
            await platform_events.resolve(db, f"connector:{connector_id}", event)
