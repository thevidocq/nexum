"""Organization pools: a user's personal named sets of organizations, to filter the queues."""
import uuid

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, Invalid, NotFound
from app.models import OrganizationPool
from app.services.context import Actor

MAX_POOLS = 50
NAME_MAX = 60


async def _visible_org_ids(db: AsyncSession, actor: Actor, ids: list[uuid.UUID]) -> list[uuid.UUID]:
    """The given organization ids the user may see, de-duplicated and order kept. Raises if any is out of scope."""
    from app.models import Organization
    wanted = list(dict.fromkeys(ids))
    if not wanted:
        raise Invalid("pool_empty", "A pool needs at least one organization.", field="organization_ids")
    rows = set((await db.scalars(select(Organization.id).where(
        Organization.id.in_(wanted), Organization.tenant_id == actor.tenant_id))).all())
    scope = actor.organization_scope()
    for oid in wanted:
        if oid not in rows or (scope is not None and oid not in scope):
            raise Invalid("organization_out_of_scope", "A pool organization is not in your scope.",
                          field="organization_ids")
    return wanted


async def list_pools(db: AsyncSession, actor: Actor) -> list[OrganizationPool]:
    return list((await db.scalars(select(OrganizationPool).where(OrganizationPool.user_id == actor.user_id)
                                  .order_by(OrganizationPool.name))).all())


async def _owned(db: AsyncSession, actor: Actor, pool_id: uuid.UUID) -> OrganizationPool:
    pool = await db.scalar(select(OrganizationPool).where(OrganizationPool.id == pool_id,
                                                          OrganizationPool.user_id == actor.user_id))
    if pool is None:
        raise NotFound("pool_not_found", "Pool not found.")
    return pool


async def owns(db: AsyncSession, actor: Actor, pool_id: uuid.UUID) -> bool:
    return await db.scalar(select(OrganizationPool.id).where(OrganizationPool.id == pool_id,
                                                             OrganizationPool.user_id == actor.user_id)) is not None


def _name(name: str) -> str:
    name = (name or "").strip()
    if not (1 <= len(name) <= NAME_MAX):
        raise Invalid("invalid_pool_name", f"The name must be 1 to {NAME_MAX} characters.", field="name")
    return name


async def create_pool(db: AsyncSession, actor: Actor, name: str, organization_ids: list[uuid.UUID]) -> OrganizationPool:
    count = len(await list_pools(db, actor))
    if count >= MAX_POOLS:
        raise Invalid("too_many_pools", f"At most {MAX_POOLS} pools.")
    pool = OrganizationPool(tenant_id=actor.tenant_id, user_id=actor.user_id, name=_name(name),
                            organization_ids=await _visible_org_ids(db, actor, organization_ids), version=1)
    db.add(pool)
    await db.flush()
    await db.refresh(pool)
    return pool


async def update_pool(db: AsyncSession, actor: Actor, pool_id: uuid.UUID, *, version: int,
                      name: str | None, organization_ids: list[uuid.UUID] | None) -> OrganizationPool:
    pool = await _owned(db, actor, pool_id)
    values: dict = {}
    if name is not None:
        values["name"] = _name(name)
    if organization_ids is not None:
        values["organization_ids"] = await _visible_org_ids(db, actor, organization_ids)
    if values:
        res = await db.execute(update(OrganizationPool).where(OrganizationPool.id == pool_id,
                                                             OrganizationPool.version == version)
                               .values(**values, version=OrganizationPool.version + 1))
        if res.rowcount != 1:
            raise Conflict("pool_conflict", "The pool changed meanwhile.")
    await db.refresh(pool)
    return pool


async def delete_pool(db: AsyncSession, actor: Actor, pool_id: uuid.UUID) -> None:
    pool = await _owned(db, actor, pool_id)
    await db.delete(pool)

