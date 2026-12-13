"""Integrations of an organization (ticketing, EDR, identity; the shared Mentis plugins) and the integration types
the Super Admin enables."""

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field

from app.api.deps import Signed, require, tenant_of
from app.core.errors import NotFound
from app.core.permissions import Perm
from app.integrations import admin

router = APIRouter(prefix="/api/v1", tags=["integrations"])
READ = require(Perm.CONNECTOR_READ)
MANAGE = require(Perm.CONNECTOR_MANAGE)
PLATFORM = require(Perm.PLATFORM_MANAGE)


class IntegrationIn(BaseModel):
    plugin: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=80)
    config: dict[str, Any]  # values of the plugin's schema; secrets omitted = kept, "" = cleared
    enabled: bool = True


class IntegrationUpdateIn(BaseModel):
    version: int
    name: str | None = Field(None, min_length=1, max_length=80)
    config: dict[str, Any] | None = None
    enabled: bool | None = None


class IntegrationOut(BaseModel):
    id: uuid.UUID
    plugin: str
    product: str
    type: str | None
    name: str
    config: dict[str, Any]
    secrets_set: dict[str, bool]
    enabled: bool
    available: bool  # plugin installed and enabled by the Super Admin
    version: int
    updated_at: datetime


class LookupIn(BaseModel):
    operation: str = Field(min_length=1, max_length=64)
    args: dict[str, Any] = Field(default_factory=dict)


class PlatformIn(BaseModel):
    version: int
    enabled: list[str] = Field(max_length=100)
    allow_private: bool  # private network addresses and plain HTTP (on-premise systems)


BASE = "/organizations/{organization_id}/integrations"


def _scoped(s: Signed, organization_id: uuid.UUID) -> uuid.UUID:
    """The caller's tenant, when the organization is among those the caller may see (else: not found)."""
    scope = s.actor.organization_scope()
    if scope is not None and organization_id not in scope:
        raise NotFound("organization_not_found", "Organization not found.")
    return tenant_of(s)


@router.get(BASE)
async def list_integrations(organization_id: uuid.UUID, s: Signed = Depends(READ)) -> dict:
    return await admin.list_for(s.db, _scoped(s, organization_id), organization_id)


@router.post(BASE, response_model=IntegrationOut, status_code=201)
async def create_integration(organization_id: uuid.UUID, body: IntegrationIn, s: Signed = Depends(MANAGE)) -> dict:
    inst = await admin.create(s.db, s.actor, _scoped(s, organization_id), organization_id, plugin=body.plugin, name=body.name,
                              config=body.config, enabled=body.enabled)
    out = await admin.view(s.db, inst)
    await s.db.commit()
    return out


@router.patch(BASE + "/{integration_id}", response_model=IntegrationOut)
async def update_integration(organization_id: uuid.UUID, integration_id: uuid.UUID, body: IntegrationUpdateIn,
                             s: Signed = Depends(MANAGE)) -> dict:
    inst = await admin.update(s.db, s.actor, _scoped(s, organization_id), organization_id, integration_id, version=body.version,
                              name=body.name, config=body.config, enabled=body.enabled)
    out = await admin.view(s.db, inst)
    await s.db.commit()
    return out


@router.delete(BASE + "/{integration_id}", status_code=204)
async def delete_integration(organization_id: uuid.UUID, integration_id: uuid.UUID,
                             s: Signed = Depends(MANAGE)) -> Response:
    await admin.delete(s.db, s.actor, _scoped(s, organization_id), organization_id, integration_id)
    await s.db.commit()
    return Response(status_code=204)


@router.post(BASE + "/{integration_id}/test")
async def test_integration(organization_id: uuid.UUID, integration_id: uuid.UUID, s: Signed = Depends(MANAGE)) -> dict:
    out = await admin.test(s.db, s.actor, _scoped(s, organization_id), organization_id, integration_id)
    await s.db.commit()
    return out


@router.post(BASE + "/{integration_id}/lookup")
async def try_lookup(organization_id: uuid.UUID, integration_id: uuid.UUID, body: LookupIn,
                     s: Signed = Depends(MANAGE)) -> dict:
    return await admin.try_lookup(s.db, _scoped(s, organization_id), organization_id, integration_id, body.operation, body.args)


@router.get("/platform/integrations")
async def platform_integrations(s: Signed = Depends(PLATFORM)) -> dict:
    return await admin.platform_view(s.db)


@router.put("/platform/integrations")
async def save_platform_integrations(body: PlatformIn, s: Signed = Depends(PLATFORM)) -> dict:
    await admin.save_platform(s.db, s.actor, version=body.version, enabled=body.enabled,
                              allow_private=body.allow_private)
    await s.db.commit()
    return await admin.platform_view(s.db)
