"""Tenant administration: customers and users of the caller's tenant."""

import uuid

from fastapi import APIRouter, Depends, Response

from app.api.deps import Signed, require, tenant_of
from app.api.schemas import (
    CustomerIn,
    CustomerOut,
    CustomerUpdateIn,
    LinkOut,
    TenantSettingsIn,
    TenantSettingsOut,
    UserInvitedOut,
    UserInviteIn,
    UserOut,
    UserUpdateIn,
)
from app.core.permissions import Perm
from app.models import User
from app.services import tenancy, users
from app.services.auth import now

router = APIRouter(prefix="/api/v1", tags=["administration"])


def user_out(u: User, customer_ids: list[uuid.UUID]) -> UserOut:
    return UserOut(
        id=u.id, email=u.email, display_name=u.display_name, role=u.role, status=u.status, language=u.language,
        all_customers=u.all_customers, customer_ids=sorted(customer_ids), mfa_required=u.mfa_required,
        mfa_enabled=u.totp_enabled, locked=bool(u.locked_until and u.locked_until > now()),
        last_login_at=u.last_login_at, created_at=u.created_at, version=u.version,
    )


# --- Tenant settings ----------------------------------------------------------

@router.get("/settings", response_model=TenantSettingsOut)
async def get_settings(s: Signed = Depends(require(Perm.SETTINGS_MANAGE))) -> TenantSettingsOut:
    t = await tenancy.get_tenant(s.db, tenant_of(s))
    return TenantSettingsOut(name=t.name, default_language=t.default_language, default_theme=t.default_theme,
                             version=t.version)


@router.patch("/settings", response_model=TenantSettingsOut)
async def update_settings(body: TenantSettingsIn,
                          s: Signed = Depends(require(Perm.SETTINGS_MANAGE))) -> TenantSettingsOut:
    t = await tenancy.update_tenant(s.db, s.actor, tenant_of(s), version=body.version,
                                    default_language=body.default_language, default_theme=body.default_theme)
    await s.db.commit()
    return TenantSettingsOut(name=t.name, default_language=t.default_language, default_theme=t.default_theme,
                             version=t.version)


# --- Customers ----------------------------------------------------------------

@router.get("/customers", response_model=list[CustomerOut])
async def list_customers(s: Signed = Depends(require(Perm.CUSTOMER_READ))) -> list:
    return await tenancy.list_customers(s.db, tenant_of(s), s.actor.customer_scope())


@router.post("/customers", response_model=CustomerOut, status_code=201)
async def create_customer(body: CustomerIn, s: Signed = Depends(require(Perm.CUSTOMER_MANAGE))):
    c = await tenancy.create_customer(s.db, s.actor, tenant_of(s), **body.model_dump())
    await s.db.commit()
    return c


@router.patch("/customers/{customer_id}", response_model=CustomerOut)
async def update_customer(customer_id: uuid.UUID, body: CustomerUpdateIn,
                          s: Signed = Depends(require(Perm.CUSTOMER_MANAGE))):
    data = body.model_dump(exclude={"version"})
    c = await tenancy.update_customer(s.db, s.actor, tenant_of(s), customer_id, version=body.version, **data)
    await s.db.commit()
    return c


@router.delete("/customers/{customer_id}", status_code=204)
async def delete_customer(customer_id: uuid.UUID, s: Signed = Depends(require(Perm.CUSTOMER_MANAGE))) -> Response:
    await tenancy.delete_customer(s.db, s.actor, tenant_of(s), customer_id)
    await s.db.commit()
    return Response(status_code=204)


# --- Users --------------------------------------------------------------------

@router.get("/users", response_model=list[UserOut])
async def list_users(s: Signed = Depends(require(Perm.USER_READ))) -> list[UserOut]:
    return [user_out(v.user, v.customer_ids) for v in await users.list_tenant_users(s.db, tenant_of(s))]


@router.post("/users", response_model=UserInvitedOut, status_code=201)
async def invite_user(body: UserInviteIn, s: Signed = Depends(require(Perm.USER_MANAGE))) -> UserInvitedOut:
    user, url, expires = await users.invite(s.db, s.actor, tenant_of(s), **body.model_dump())
    ids = await users.customer_ids_of(s.db, user.id)
    await s.db.commit()
    return UserInvitedOut(user=user_out(user, ids), invitation=LinkOut(url=url, expires_at=expires))


@router.patch("/users/{user_id}", response_model=UserOut)
async def update_user(user_id: uuid.UUID, body: UserUpdateIn, s: Signed = Depends(require(Perm.USER_MANAGE))) -> UserOut:
    view = await users.update_user(s.db, s.actor, tenant_of(s), user_id, **body.model_dump())
    await s.db.commit()
    return user_out(view.user, view.customer_ids)


@router.delete("/users/{user_id}", status_code=204)
async def delete_user(user_id: uuid.UUID, s: Signed = Depends(require(Perm.USER_MANAGE))) -> Response:
    await users.delete_user(s.db, s.actor, tenant_of(s), user_id)
    await s.db.commit()
    return Response(status_code=204)


@router.post("/users/{user_id}/reset-mfa", status_code=204)
async def reset_mfa(user_id: uuid.UUID, s: Signed = Depends(require(Perm.USER_MANAGE))) -> Response:
    user = await users.get_tenant_user(s.db, tenant_of(s), user_id)
    await users.reset_mfa(s.db, s.actor, user)
    await s.db.commit()
    return Response(status_code=204)


@router.post("/users/{user_id}/reset-link", response_model=LinkOut)
async def reset_link(user_id: uuid.UUID, s: Signed = Depends(require(Perm.USER_MANAGE))) -> LinkOut:
    user = await users.get_tenant_user(s.db, tenant_of(s), user_id)
    url, expires = await users.reset_link(s.db, s.actor, user)
    await s.db.commit()
    return LinkOut(url=url, expires_at=expires)


@router.post("/users/{user_id}/invitation", response_model=LinkOut)
async def reissue_invitation(user_id: uuid.UUID, s: Signed = Depends(require(Perm.USER_MANAGE))) -> LinkOut:
    user = await users.get_tenant_user(s.db, tenant_of(s), user_id)
    url, expires = await users.reinvite(s.db, s.actor, user)
    await s.db.commit()
    return LinkOut(url=url, expires_at=expires)
