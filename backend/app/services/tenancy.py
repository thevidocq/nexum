"""Tenants (platform side) and customers (tenant side)."""

import re
import uuid

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, Invalid, NotFound
from app.models import Customer, Tenant, User
from app.services import audit
from app.services.context import Actor

SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{1,38}[a-z0-9]$")
CODE = re.compile(r"^[A-Z0-9][A-Z0-9_-]{0,23}$")


# --- Tenants -----------------------------------------------------------------

async def list_tenants(db: AsyncSession) -> list[tuple[Tenant, int, int]]:
    """Tenants with their user and customer counts."""
    users = select(User.tenant_id, func.count().label("n")).group_by(User.tenant_id).subquery()
    customers = select(Customer.tenant_id, func.count().label("n")).group_by(Customer.tenant_id).subquery()
    rows = (await db.execute(
        select(Tenant, func.coalesce(users.c.n, 0), func.coalesce(customers.c.n, 0))
        .outerjoin(users, users.c.tenant_id == Tenant.id)
        .outerjoin(customers, customers.c.tenant_id == Tenant.id)
        .order_by(func.lower(Tenant.name))
    )).all()
    return [(t, u, c) for t, u, c in rows]


async def create_tenant(db: AsyncSession, actor: Actor, *, name: str, slug: str, default_language: str) -> Tenant:
    if not SLUG.match(slug):
        raise Invalid("invalid_slug", "Use 3-40 lower-case letters, digits and hyphens.")
    tenant = Tenant(name=name.strip(), slug=slug, default_language=default_language)
    db.add(tenant)
    try:
        await db.flush()
    except IntegrityError as exc:
        raise Conflict("tenant_exists", "A tenant with this name or slug already exists.") from exc
    await audit.record(db, actor, "tenant.created", tenant_id=None, target_type="tenant", target_id=tenant.id,
                       target_label=tenant.name, changes={"name": tenant.name, "slug": slug,
                                                          "default_language": default_language})
    return tenant


async def get_tenant(db: AsyncSession, tenant_id: uuid.UUID) -> Tenant:
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise NotFound("tenant_not_found", "Tenant not found.")
    return tenant


def _tenant_snapshot(t: Tenant) -> dict:
    return {"name": t.name, "default_language": t.default_language, "default_theme": t.default_theme,
            "status": t.status}


async def update_tenant(db: AsyncSession, actor: Actor, tenant_id: uuid.UUID, *, version: int,
                        name: str | None = None, default_language: str | None = None,
                        default_theme: str | None = None, status: str | None = None) -> Tenant:
    tenant = await get_tenant(db, tenant_id)
    before = _tenant_snapshot(tenant)
    values = {k: v for k, v in {"name": name, "default_language": default_language, "default_theme": default_theme,
                                "status": status}.items() if v is not None}
    try:
        res = await db.execute(update(Tenant).where(Tenant.id == tenant_id, Tenant.version == version)
                               .values(**values, version=Tenant.version + 1))
    except IntegrityError as exc:
        raise Conflict("tenant_exists", "A tenant with this name already exists.") from exc
    if res.rowcount != 1:
        raise Conflict("version_conflict", "This tenant was changed by someone else. Reload and try again.")
    await db.refresh(tenant)
    after = _tenant_snapshot(tenant)
    diff = audit.diff(before, after)
    if diff.get("status", [None, None])[1] == "suspended":
        await audit.record(db, actor, "tenant.suspended", tenant_id=None, target_type="tenant", target_id=tenant.id,
                           target_label=tenant.name)
    if diff:
        # Super Admin changes go to the platform chain, a Tenant Admin's to the tenant's own chain.
        await audit.record(db, actor, "tenant.updated", tenant_id=actor.tenant_id, target_type="tenant",
                           target_id=tenant.id, target_label=tenant.name, changes=diff)
    return tenant


# --- Customers ---------------------------------------------------------------

async def list_customers(db: AsyncSession, tenant_id: uuid.UUID, scope: frozenset[uuid.UUID] | None) -> list[Customer]:
    q = select(Customer).where(Customer.tenant_id == tenant_id)
    if scope is not None:
        q = q.where(Customer.id.in_(scope))
    return list((await db.scalars(q.order_by(func.lower(Customer.name)))).all())


async def get_customer(db: AsyncSession, tenant_id: uuid.UUID, customer_id: uuid.UUID) -> Customer:
    c = await db.scalar(select(Customer).where(Customer.id == customer_id, Customer.tenant_id == tenant_id))
    if c is None:
        raise NotFound("customer_not_found", "Customer not found.")
    return c


def _snap(c: Customer) -> dict:
    return {"name": c.name, "code": c.code, "description": c.description, "active": c.active}


async def create_customer(db: AsyncSession, actor: Actor, tenant_id: uuid.UUID, *, name: str, code: str,
                          description: str | None) -> Customer:
    code = code.strip().upper()
    if not CODE.match(code):
        raise Invalid("invalid_customer_code", "Use 1-24 upper-case letters, digits, '-' or '_'.")
    c = Customer(tenant_id=tenant_id, name=name.strip(), code=code, description=(description or "").strip() or None)
    db.add(c)
    try:
        await db.flush()
    except IntegrityError as exc:
        raise Conflict("customer_exists", "A customer with this name or code already exists.") from exc
    await audit.record(db, actor, "customer.created", tenant_id=tenant_id, target_type="customer", target_id=c.id,
                       target_label=c.name, changes=_snap(c))
    return c


async def update_customer(db: AsyncSession, actor: Actor, tenant_id: uuid.UUID, customer_id: uuid.UUID, *,
                          version: int, **changes) -> Customer:
    c = await get_customer(db, tenant_id, customer_id)
    before = _snap(c)
    values = {k: v for k, v in changes.items() if v is not None}
    if "code" in values:
        values["code"] = values["code"].strip().upper()
        if not CODE.match(values["code"]):
            raise Invalid("invalid_customer_code", "Use 1-24 upper-case letters, digits, '-' or '_'.")
    try:
        res = await db.execute(update(Customer).where(Customer.id == c.id, Customer.version == version)
                               .values(**values, version=Customer.version + 1))
    except IntegrityError as exc:
        raise Conflict("customer_exists", "A customer with this name or code already exists.") from exc
    if res.rowcount != 1:
        raise Conflict("version_conflict", "This customer was changed by someone else. Reload and try again.")
    await db.refresh(c)
    diff = audit.diff(before, _snap(c))
    if diff:
        await audit.record(db, actor, "customer.updated", tenant_id=tenant_id, target_type="customer",
                           target_id=c.id, target_label=c.name, changes=diff)
    return c


async def delete_customer(db: AsyncSession, actor: Actor, tenant_id: uuid.UUID, customer_id: uuid.UUID) -> None:
    c = await get_customer(db, tenant_id, customer_id)
    await audit.record(db, actor, "customer.deleted", tenant_id=tenant_id, target_type="customer", target_id=c.id,
                       target_label=c.name, changes=_snap(c))
    await db.delete(c)
    try:
        await db.flush()
    except IntegrityError as exc:  # connectors and alarms keep their customer (ON DELETE RESTRICT)
        raise Conflict("customer_in_use", "The customer has connectors or alarms: deactivate it instead.") from exc
