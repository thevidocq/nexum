"""Tenant administration: organizations and users of the caller's tenant."""

import uuid

from fastapi import APIRouter, Depends, Response

from app.api.deps import Signed, require, tenant_of
from app.api.schemas import (
    LinkOut,
    OrganizationIn,
    OrganizationOut,
    OrganizationUpdateIn,
    TenantSettingsIn,
    TenantSettingsOut,
    UserInvitedOut,
    UserInviteIn,
    UserOut,
    UserUpdateIn,
)
from app.core.errors import Invalid, NotFound
from app.core.permissions import Perm
from app.models import User
from app.services import tenancy, users
from app.services.auth import now

router = APIRouter(prefix="/api/v1", tags=["administration"])


def user_out(u: User, organization_ids: list[uuid.UUID]) -> UserOut:
    return UserOut(
        id=u.id, email=u.email, display_name=u.display_name, role=u.role, status=u.status, language=u.language,
        all_organizations=u.all_organizations, organization_ids=sorted(organization_ids), mfa_required=u.mfa_required,
        mfa_enabled=u.totp_enabled, locked=bool(u.locked_until and u.locked_until > now()),
        last_login_at=u.last_login_at, created_at=u.created_at, version=u.version,
    )


# --- Tenant settings ----------------------------------------------------------

@router.get("/settings", response_model=TenantSettingsOut)
async def get_settings(s: Signed = Depends(require(Perm.SETTINGS_MANAGE))) -> TenantSettingsOut:
    t = await tenancy.get_tenant(s.db, tenant_of(s))
    return TenantSettingsOut(name=t.name, default_language=t.default_language, default_theme=t.default_theme,
                             stalled_warn_hours=t.stalled_warn_hours, stalled_release_hours=t.stalled_release_hours,
                             version=t.version)


@router.patch("/settings", response_model=TenantSettingsOut)
async def update_settings(body: TenantSettingsIn,
                          s: Signed = Depends(require(Perm.SETTINGS_MANAGE))) -> TenantSettingsOut:
    if body.stalled_release_hours and body.stalled_warn_hours == 0:
        raise Invalid("stalled_warn_required", "Set a warning time before an automatic release.", field="stalled_warn_hours")
    t = await tenancy.update_tenant(s.db, s.actor, tenant_of(s), version=body.version,
                                    default_language=body.default_language, default_theme=body.default_theme,
                                    stalled_warn_hours=body.stalled_warn_hours,
                                    stalled_release_hours=body.stalled_release_hours)
    await s.db.commit()
    return TenantSettingsOut(name=t.name, default_language=t.default_language, default_theme=t.default_theme,
                             stalled_warn_hours=t.stalled_warn_hours, stalled_release_hours=t.stalled_release_hours,
                             version=t.version)


# --- Organizations ----------------------------------------------------------------

@router.get("/organizations", response_model=list[OrganizationOut])
async def list_organizations(s: Signed = Depends(require(Perm.ORGANIZATION_READ))) -> list:
    return await tenancy.list_organizations(s.db, tenant_of(s), s.actor.organization_scope())


@router.get("/organizations/{organization_id}", response_model=OrganizationOut)
async def get_organization(organization_id: uuid.UUID, s: Signed = Depends(require(Perm.ORGANIZATION_READ))):
    scope = s.actor.organization_scope()
    if scope is not None and organization_id not in scope:
        raise NotFound("organization_not_found", "Organization not found.")
    return await tenancy.get_organization(s.db, tenant_of(s), organization_id)


@router.post("/organizations", response_model=OrganizationOut, status_code=201)
async def create_organization(body: OrganizationIn, s: Signed = Depends(require(Perm.ORGANIZATION_MANAGE))):
    c = await tenancy.create_organization(s.db, s.actor, tenant_of(s), **body.model_dump())
    await s.db.commit()
    return c


@router.patch("/organizations/{organization_id}", response_model=OrganizationOut)
async def update_organization(organization_id: uuid.UUID, body: OrganizationUpdateIn,
                          s: Signed = Depends(require(Perm.ORGANIZATION_MANAGE))):
    data = body.model_dump(exclude={"version"})
    c = await tenancy.update_organization(s.db, s.actor, tenant_of(s), organization_id, version=body.version, **data)
    await s.db.commit()
    return c


@router.delete("/organizations/{organization_id}", status_code=204)
async def delete_organization(organization_id: uuid.UUID, s: Signed = Depends(require(Perm.ORGANIZATION_MANAGE))) -> Response:
    await tenancy.delete_organization(s.db, s.actor, tenant_of(s), organization_id)
    await s.db.commit()
    return Response(status_code=204)


# --- Users --------------------------------------------------------------------

@router.get("/users", response_model=list[UserOut])
async def list_users(s: Signed = Depends(require(Perm.USER_READ))) -> list[UserOut]:
    return [user_out(v.user, v.organization_ids) for v in await users.list_tenant_users(s.db, tenant_of(s))]


@router.post("/users", response_model=UserInvitedOut, status_code=201)
async def invite_user(body: UserInviteIn, s: Signed = Depends(require(Perm.USER_MANAGE))) -> UserInvitedOut:
    user, url, expires = await users.invite(s.db, s.actor, tenant_of(s), **body.model_dump())
    ids = await users.organization_ids_of(s.db, user.id)
    await s.db.commit()
    return UserInvitedOut(user=user_out(user, ids), invitation=LinkOut(url=url, expires_at=expires))


@router.patch("/users/{user_id}", response_model=UserOut)
async def update_user(user_id: uuid.UUID, body: UserUpdateIn, s: Signed = Depends(require(Perm.USER_MANAGE))) -> UserOut:
    view = await users.update_user(s.db, s.actor, tenant_of(s), user_id, **body.model_dump())
    await s.db.commit()
    return user_out(view.user, view.organization_ids)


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
