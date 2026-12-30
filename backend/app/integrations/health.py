"""Whether each integration answers: its last answer and its last failure, for System status, and an event for the
administrators when its credentials are refused (nobody else would notice: an investigation goes on without it).

In a transaction of its own: a lookup is a read, and what it says of the system stays whatever its caller does."""

from datetime import UTC, datetime

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.contract import Connector
from app.core.db import session_scope
from app.models import Integration
from app.services import platform_events

EVENT = "integration.failing"
NOT_THE_PRODUCT = {"busy"}  # the call never left


def _component(inst: Integration) -> str:
    return f"integration:{inst.id}"


async def answered(inst: Integration) -> None:
    async with session_scope("tenant", inst.tenant_id) as db:
        await db.execute(update(Integration).where(Integration.id == inst.id).values(
            last_ok_at=datetime.now(UTC), updated_at=Integration.updated_at))
        await platform_events.resolve(db, _component(inst), EVENT)
        await db.commit()


async def forgotten(db: AsyncSession, inst: Integration) -> None:
    """Configured again, turned off or deleted, in the caller's transaction: its problems are no longer to look at."""
    for event in (EVENT, "playbook.run.failed"):
        await platform_events.resolve(db, _component(inst), event)


async def failed(inst: Integration, c: Connector, code: str) -> None:
    if code in NOT_THE_PRODUCT:
        return
    async with session_scope("tenant", inst.tenant_id) as db:
        in_use = await db.scalar(update(Integration).where(Integration.id == inst.id).values(
            last_error_at=datetime.now(UTC), last_error_code=code, updated_at=Integration.updated_at)
            .returning(Integration.enabled))  # turned off or deleted while it answered: no problem to look at
        if code == "permission_denied" and in_use:
            await platform_events.open_problem(
                db, _component(inst), EVENT, f"{c.manifest.label} ({inst.name}) refuses its credentials",
                tenant_id=inst.tenant_id, details={"integration_id": str(inst.id), "error_code": code})
        await db.commit()
