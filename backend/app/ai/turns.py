"""The queue of the investigations, of the whole platform: which one starts next and the place of each. They start in the
order they were asked for; those of a case in the order it gives them (app.cases.analyses)."""

import uuid
from typing import Any

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.sql.elements import ColumnElement

from app.core.db import session_scope
from app.models import AiRun
from app.services import working


def on_its_own() -> ColumnElement[bool]:
    """No analyst asked for it: an automatic run, or an analysis made for the automatic run of a case."""
    of = aliased(AiRun)
    return or_(AiRun.trigger == "automatic", and_(AiRun.trigger == "case", exists().where(
        of.id == AiRun.case_run_id, of.trigger == "automatic")))


def may_start() -> ColumnElement[bool]:
    """Not one that starts on its own in an organization turned off (app.services.working). What an analyst asked for runs
    all the same. Nor one that waits for room within the usage limits (app.ai.engine)."""
    return and_(or_(AiRun.not_before.is_(None), AiRun.not_before <= func.now()),
                or_(~on_its_own(), AiRun.organization_id.in_(working.organizations())))


async def starts(run_id: uuid.UUID) -> bool:
    async with session_scope("platform") as pdb:  # a tenant's own session does not see the tenant's row
        return await pdb.scalar(select(AiRun.id).where(AiRun.id == run_id, may_start())) is not None


async def waiting(pdb: AsyncSession) -> list[uuid.UUID]:
    """The runs that can start as soon as there is a place, the next one first (platform scope). Not here: that of a case
    whose alarms are still being investigated, and what starts on its own in an organization turned off."""
    part = aliased(AiRun)
    return list((await pdb.scalars(select(AiRun.id).where(
        AiRun.status == "queued",
        ~exists().where(part.case_run_id == AiRun.id, part.status.in_(("queued", "running"))),
        may_start(),
    ).order_by(AiRun.created_at, AiRun.id))).all())


async def places(run_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, Any]]:
    """The place of these runs in the queue. The places are shared by all tenants, so is the count: a number, nothing of
    whose the others are."""
    if not run_ids:
        return {}
    async with session_scope("platform", aside=True) as pdb:
        queue = await waiting(pdb)
    wanted = set(run_ids)
    return {r: {"position": i, "total": len(queue)} for i, r in enumerate(queue, 1) if r in wanted}
