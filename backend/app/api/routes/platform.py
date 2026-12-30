"""Platform administration (super admins): tenants, their administrators, super admins."""

import uuid

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select

from app.api.deps import Signed, require
from app.api.routes.admin import user_out
from app.api.schemas import (
    AdminInviteIn,
    AdminStatusIn,
    LinkOut,
    PlatformStatusOut,
    TenantCreatedOut,
    TenantIn,
    TenantOut,
    TenantUpdateIn,
    UserInvitedOut,
    UserOut,
)
from app.core.permissions import Perm, Role
from app.models import User
from app.services import system_status, tenancy, users

router = APIRouter(prefix="/api/v1/platform", tags=["platform"])


def tenant_out(t, n_users: int = 0, n_organizations: int = 0) -> TenantOut:
    return TenantOut(id=t.id, name=t.name, slug=t.slug, status=t.status, default_language=t.default_language,
                     default_theme=t.default_theme, simulated=t.simulated,
                     version=t.version, created_at=t.created_at, users=n_users, organizations=n_organizations)


@router.get("/tenants", response_model=list[TenantOut])
async def list_tenants(s: Signed = Depends(require(Perm.PLATFORM_MANAGE))) -> list[TenantOut]:
    return [tenant_out(t, u, c) for t, u, c in await tenancy.list_tenants(s.db)]


@router.post("/tenants", response_model=TenantCreatedOut, status_code=201)
async def create_tenant(body: TenantIn, s: Signed = Depends(require(Perm.PLATFORM_MANAGE))) -> TenantCreatedOut:
    tenant = await tenancy.create_tenant(s.db, s.actor, name=body.name, slug=body.slug,
                                         default_language=body.default_language)
    _, url, expires = await users.invite(s.db, s.actor, tenant.id, email=body.admin_email,
                                         display_name=body.admin_name, role=Role.TENANT_ADMIN.value,
                                         language=body.default_language)
    await s.db.commit()
    return TenantCreatedOut(tenant=tenant_out(tenant, 1, 0), admin_invitation=LinkOut(url=url, expires_at=expires))


@router.patch("/tenants/{tenant_id}", response_model=TenantOut)
async def update_tenant(tenant_id: uuid.UUID, body: TenantUpdateIn,
                        s: Signed = Depends(require(Perm.PLATFORM_MANAGE))) -> TenantOut:
    t = await tenancy.update_tenant(s.db, s.actor, tenant_id, **body.model_dump())
    await s.db.commit()
    return tenant_out(t)


@router.get("/tenants/{tenant_id}/admins", response_model=list[UserOut])
async def tenant_admins(tenant_id: uuid.UUID, s: Signed = Depends(require(Perm.PLATFORM_MANAGE))) -> list[UserOut]:
    await tenancy.get_tenant(s.db, tenant_id)
    rows = (await s.db.scalars(select(User).where(User.tenant_id == tenant_id, User.role == Role.TENANT_ADMIN.value)
                               .order_by(func.lower(User.display_name)))).all()
    return [user_out(u, []) for u in rows]


@router.post("/tenants/{tenant_id}/admins", response_model=UserInvitedOut, status_code=201)
async def invite_tenant_admin(tenant_id: uuid.UUID, body: AdminInviteIn,
                              s: Signed = Depends(require(Perm.PLATFORM_MANAGE))) -> UserInvitedOut:
    tenant = await tenancy.get_tenant(s.db, tenant_id)
    user, url, expires = await users.invite(s.db, s.actor, tenant.id, email=body.email, display_name=body.display_name,
                                            role=Role.TENANT_ADMIN.value, language=tenant.default_language)
    await s.db.commit()
    return UserInvitedOut(user=user_out(user, []), invitation=LinkOut(url=url, expires_at=expires))


@router.get("/admins", response_model=list[UserOut])
async def list_super_admins(s: Signed = Depends(require(Perm.PLATFORM_MANAGE))) -> list[UserOut]:
    rows = (await s.db.scalars(select(User).where(User.tenant_id.is_(None)).order_by(func.lower(User.display_name)))).all()
    return [user_out(u, []) for u in rows]


@router.post("/admins", response_model=UserInvitedOut, status_code=201)
async def invite_super_admin(body: AdminInviteIn, s: Signed = Depends(require(Perm.PLATFORM_MANAGE))) -> UserInvitedOut:
    user, url, expires = await users.invite(s.db, s.actor, None, email=body.email, display_name=body.display_name,
                                            role=Role.SUPER_ADMIN.value)
    await s.db.commit()
    return UserInvitedOut(user=user_out(user, []), invitation=LinkOut(url=url, expires_at=expires))


@router.post("/users/{user_id}/invitation", response_model=LinkOut)
async def reissue_invitation(user_id: uuid.UUID, s: Signed = Depends(require(Perm.PLATFORM_MANAGE))) -> LinkOut:
    """New invitation link for a tenant admin or super admin who has not accepted yet."""
    url, expires = await users.reinvite(s.db, s.actor, await users.get_administrator(s.db, user_id))
    await s.db.commit()
    return LinkOut(url=url, expires_at=expires)


@router.patch("/users/{user_id}", response_model=UserOut)
async def set_administrator_status(user_id: uuid.UUID, body: AdminStatusIn,
                                   s: Signed = Depends(require(Perm.PLATFORM_MANAGE))) -> UserOut:
    """Disable a tenant admin or a super admin (their sessions end), or enable them again."""
    user = await users.set_administrator_status(s.db, s.actor, user_id, version=body.version, status=body.status)
    await s.db.commit()
    return user_out(user, [])


@router.post("/users/{user_id}/reset-mfa", status_code=204)
async def reset_administrator_mfa(user_id: uuid.UUID, s: Signed = Depends(require(Perm.PLATFORM_MANAGE))) -> Response:
    await users.reset_mfa(s.db, s.actor, await users.get_administrator(s.db, user_id))
    await s.db.commit()
    return Response(status_code=204)


@router.post("/users/{user_id}/reset-link", response_model=LinkOut)
async def administrator_reset_link(user_id: uuid.UUID, s: Signed = Depends(require(Perm.PLATFORM_MANAGE))) -> LinkOut:
    url, expires = await users.reset_link(s.db, s.actor, await users.get_administrator(s.db, user_id))
    await s.db.commit()
    return LinkOut(url=url, expires_at=expires)


@router.get("/status", response_model=PlatformStatusOut)
async def platform_status(s: Signed = Depends(require(Perm.PLATFORM_MANAGE))) -> PlatformStatusOut:
    return PlatformStatusOut(**await system_status.platform_status(s.db))
