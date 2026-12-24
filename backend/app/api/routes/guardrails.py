"""Guardrails of the platform, the tenant and each organization (app/guardrails)."""

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.deps import Signed, require, tenant_of
from app.api.schemas import Out
from app.core.permissions import Perm
from app.guardrails import service
from app.services import tenancy

router = APIRouter(prefix="/api/v1", tags=["guardrails"])

TENANT = require(Perm.SETTINGS_MANAGE)
PLATFORM = require(Perm.PLATFORM_MANAGE)
Value = int | str | list[str] | None


class DifferingOut(Out):
    id: str
    name: str
    active: bool
    value: Value


class GuardrailOut(Out):
    key: str
    group: str
    kind: str  # fixed | switch | number | choice | tables
    active: bool
    value: Value
    default_active: bool
    default_value: Value
    custom: bool
    switchable: bool
    locked: bool  # enforced by the platform
    low: int
    high: int
    unit: str
    options: list[str]
    hits: int | None           # of an organization, when they are counted
    trend: list[int] | None
    differing: list[DifferingOut]


class ChangeOut(Out):
    at: datetime
    by: str | None


class GuardrailsOut(Out):
    level: str
    version: int
    items: list[GuardrailOut]
    last_change: ChangeOut | None


class RecentOut(Out):
    alarm_id: str
    ref: str | None
    title: str
    detail: str | None
    at: datetime


class HistoryOut(ChangeOut):
    before: dict[str, Any]
    after: dict[str, Any]


class DetailOut(Out):
    recent: list[RecentOut]
    changes: list[HistoryOut]


class ChangeIn(BaseModel):
    version: int
    active: bool | None = None
    value: int | str | list[str] | None = None
    reset: bool = False


async def _organization(s: Signed, organization_id: uuid.UUID) -> uuid.UUID:
    tid = tenant_of(s)
    await tenancy.get_organization(s.db, tid, organization_id)
    return tid


async def _change(s: Signed, level: str, tid: uuid.UUID | None, oid: uuid.UUID | None, key: str, body: ChangeIn) -> dict:
    await service.change(s.db, s.actor, level, tid, oid, key, version=body.version, active=body.active, value=body.value,
                         reset=body.reset)
    await s.db.commit()
    return await service.view(s.db, level, tid, oid)


@router.get("/guardrails", response_model=GuardrailsOut)
async def tenant_guardrails(s: Signed = Depends(TENANT)) -> dict:
    return await service.view(s.db, "tenant", tenant_of(s), None)


@router.get("/guardrails/{key}", response_model=DetailOut)
async def tenant_guardrail(key: str, s: Signed = Depends(TENANT)) -> dict:
    return await service.detail(s.db, "tenant", tenant_of(s), None, key)


@router.patch("/guardrails/{key}", response_model=GuardrailsOut)
async def change_tenant_guardrail(key: str, body: ChangeIn, s: Signed = Depends(TENANT)) -> dict:
    return await _change(s, "tenant", tenant_of(s), None, key, body)


@router.get("/organizations/{organization_id}/guardrails", response_model=GuardrailsOut)
async def organization_guardrails(organization_id: uuid.UUID, s: Signed = Depends(TENANT)) -> dict:
    return await service.view(s.db, "organization", await _organization(s, organization_id), organization_id)


@router.get("/organizations/{organization_id}/guardrails/{key}", response_model=DetailOut)
async def organization_guardrail(organization_id: uuid.UUID, key: str, s: Signed = Depends(TENANT)) -> dict:
    return await service.detail(s.db, "organization", await _organization(s, organization_id), organization_id, key)


@router.patch("/organizations/{organization_id}/guardrails/{key}", response_model=GuardrailsOut)
async def change_organization_guardrail(organization_id: uuid.UUID, key: str, body: ChangeIn,
                                        s: Signed = Depends(TENANT)) -> dict:
    return await _change(s, "organization", await _organization(s, organization_id), organization_id, key, body)


@router.get("/platform/guardrails", response_model=GuardrailsOut)
async def platform_guardrails(s: Signed = Depends(PLATFORM)) -> dict:
    return await service.view(s.db, "platform", None, None)


@router.get("/platform/guardrails/{key}", response_model=DetailOut)
async def platform_guardrail(key: str, s: Signed = Depends(PLATFORM)) -> dict:
    return await service.detail(s.db, "platform", None, None, key)


@router.patch("/platform/guardrails/{key}", response_model=GuardrailsOut)
async def change_platform_guardrail(key: str, body: ChangeIn, s: Signed = Depends(PLATFORM)) -> dict:
    return await _change(s, "platform", None, None, key, body)
