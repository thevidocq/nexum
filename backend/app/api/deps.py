"""Request dependencies: database session in the right scope, the signed-in actor, permission checks."""

import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import security
from app.core.config import get_settings
from app.core.db import new_session, set_scope
from app.core.errors import Forbidden, NotAuthenticated
from app.core.logging import bind_context
from app.core.permissions import Perm
from app.models import AuthSession, User
from app.services import audit, auth, users
from app.services.context import Actor, anonymous


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def request_id(request: Request) -> str | None:
    return request.scope.get("state", {}).get("request_id")


def anonymous_actor(request: Request) -> Actor:
    return anonymous(client_ip(request), request.headers.get("user-agent"), request_id(request))


async def platform_db() -> AsyncIterator[AsyncSession]:
    """Platform scope: authentication flows and super admin routes only."""
    session = new_session("platform")
    try:
        yield session
    finally:
        await session.close()


@dataclass
class Signed:
    actor: Actor
    user: User
    session: AuthSession
    db: AsyncSession


async def signed_in(request: Request) -> AsyncIterator[Signed]:
    """Resolve the session cookie, then hand the route a database session in the user's own scope."""
    token = request.cookies.get(get_settings().session_cookie_name)
    if not token:
        raise NotAuthenticated()
    db = new_session("platform")
    try:
        user, sess = await auth.resolve_session(db, token)
        organization_ids = frozenset(await users.organization_ids_of(db, user.id)) if user.tenant_id else frozenset()
        await db.commit()  # end the platform-scope transaction before switching scope
        actor = Actor(
            user_id=user.id, tenant_id=user.tenant_id, role=user.role, label=user.email,
            all_organizations=user.all_organizations, organization_ids=organization_ids, ip=client_ip(request),
            user_agent=request.headers.get("user-agent"), session_ref=security.hash_token(token)[:12],
            request_id=request_id(request), name=user.display_name,
        )
        if actor.is_platform:
            set_scope(db, "platform")
        else:
            set_scope(db, "tenant", user.tenant_id)
        bind_context(user_id=user.id, tenant_id=user.tenant_id)
        yield Signed(actor=actor, user=user, session=sess, db=db)
    finally:
        await db.close()


async def deny(s: Signed, perm: Perm) -> None:
    """Audit a permission denial and raise 403."""
    await s.db.rollback()
    await audit.record(s.db, s.actor, "access.denied", tenant_id=s.actor.tenant_id, outcome="denied",
                       changes={"permission": perm.value})
    await s.db.commit()
    raise Forbidden(permission=perm.value)


def require(*perms: Perm) -> Callable:
    """Dependency: the signed-in user must hold at least one of `perms`. A denial is audited."""

    async def dep(s: Signed = Depends(signed_in)) -> Signed:
        if not any(s.actor.can(p) for p in perms):
            await deny(s, perms[0])
        return s

    return dep


def tenant_of(s: Signed) -> uuid.UUID:
    """The tenant of a tenant-scoped request (platform users have none)."""
    if s.actor.tenant_id is None:
        raise Forbidden("tenant_required", "This action belongs to a tenant.")
    return s.actor.tenant_id
