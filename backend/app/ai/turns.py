"""The queue of the investigations, of the whole platform: which one starts next and the place of each. They start in the
order they were asked for; those of a case in the order it gives them (app.cases.analyses)."""

import uuid
from typing import Any

from sqlalchemy import exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.db import session_scope
from app.models import AiRun
from app.services import working


async def waiting(pdb: AsyncSession) -> list[uuid.UUID]:
    """The runs that can start as soon as there is a place, the next one first (platform scope). Not here: that of a case
    whose alarms are still being investigated, and an automatic one of an organization turned off."""
    part = aliased(AiRun)
    return list((await pdb.scalars(select(AiRun.id).where(
        AiRun.status == "queued",
        ~exists().where(part.case_run_id == AiRun.id, part.status.in_(("queued", "running"))),
        or_(AiRun.trigger != "automatic", AiRun.organization_id.in_(working.organizations())),
    ).order_by(AiRun.created_at, AiRun.id))).all())


async def places(run_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, Any]]:
    """The place of these runs in the queue. The places are shared by all tenants, so is the count: a number, nothing of
    whose the others are."""
    if not run_ids:
        return {}
    async with session_scope("platform") as pdb:
        queue = await waiting(pdb)
    wanted = set(run_ids)
    return {r: {"position": i, "total": len(queue)} for i, r in enumerate(queue, 1) if r in wanted}
