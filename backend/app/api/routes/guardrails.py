"""Guardrails of the platform, the tenant and each organization (app/guardrails)."""

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import AfterValidator, BaseModel, Field

from app.api.deps import Signed, require, tenant_of
from app.api.schemas import Out
from app.core.permissions import Perm
from app.guardrails import rules, service
from app.guardrails.preview import preview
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


def _plain(value: str) -> str:
    """Text the database can hold."""
    if "\x00" in value:
        raise ValueError("a null character is not allowed")
    try:
        value.encode()
    except UnicodeEncodeError as exc:
        raise ValueError("not valid text") from exc
    return value


Text = Annotated[str, AfterValidator(_plain)]
Version = Annotated[int, Field(ge=0, le=2**31 - 1)]


class ConditionIO(BaseModel):
    field: Text = Field(max_length=40)
    op: Text = Field(max_length=40)
    values: list[Text] = Field(max_length=200)


class ActionIO(BaseModel):
    type: Text = Field(max_length=40)
    value: Text | None = Field(default=None, max_length=40)


class RuleOut(Out):
    id: str
    name: str
    enabled: bool
    conditions: list[ConditionIO]
    actions: list[ActionIO]
    version: int
    hits: int
    trend: list[int]


class GuardrailsOut(Out):
    level: str
    version: int
    items: list[GuardrailOut]
    rules: list[RuleOut]  # of an organization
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


class RuleHistoryOut(ChangeOut):
    action: str  # created | updated | deleted
    before: dict[str, Any] | None
    after: dict[str, Any] | None


class RuleDetailOut(Out):
    recent: list[RecentOut]
    changes: list[RuleHistoryOut]


class PreviewIn(BaseModel):
    conditions: list[ConditionIO] = Field(max_length=50)


class PreviewOut(Out):
    count: int
    alarms: list[RecentOut]


class RuleIn(PreviewIn):
    name: Text = Field(max_length=300)
    actions: list[ActionIO] = Field(max_length=20)

    def content(self) -> dict[str, Any]:
        return {"name": self.name, "conditions": [c.model_dump() for c in self.conditions],
                "actions": [a.model_dump() for a in self.actions]}


class RuleChangeIn(RuleIn):
    version: Version
    enabled: bool


class ChangeIn(BaseModel):
    version: Version
    active: bool | None = None
    value: int | Text | list[Text] | None = None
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


RULES = "/organizations/{organization_id}/guardrail-rules"


@router.post(RULES, response_model=GuardrailsOut, status_code=201)
async def create_rule(organization_id: uuid.UUID, body: RuleIn, s: Signed = Depends(TENANT)) -> dict:
    tid = await _organization(s, organization_id)
    await rules.create(s.db, s.actor, tid, organization_id, **body.content())
    await s.db.commit()
    return await service.view(s.db, "organization", tid, organization_id)


@router.post(RULES + "/preview", response_model=PreviewOut)
async def preview_rule(organization_id: uuid.UUID, body: PreviewIn, s: Signed = Depends(TENANT)) -> dict:
    await _organization(s, organization_id)
    return await preview(s.db, organization_id, [c.model_dump() for c in body.conditions])


@router.get(RULES + "/{rule_id}", response_model=RuleDetailOut)
async def rule_detail(organization_id: uuid.UUID, rule_id: uuid.UUID, s: Signed = Depends(TENANT)) -> dict:
    tid = await _organization(s, organization_id)
    return await service.rule_detail(s.db, await rules.get(s.db, tid, organization_id, rule_id))


@router.patch(RULES + "/{rule_id}", response_model=GuardrailsOut)
async def change_rule(organization_id: uuid.UUID, rule_id: uuid.UUID, body: RuleChangeIn, s: Signed = Depends(TENANT)) -> dict:
    tid = await _organization(s, organization_id)
    rule = await rules.get(s.db, tid, organization_id, rule_id)
    await rules.change(s.db, s.actor, rule, version=body.version, enabled=body.enabled, **body.content())
    await s.db.commit()
    s.db.expire_all()
    return await service.view(s.db, "organization", tid, organization_id)


@router.delete(RULES + "/{rule_id}", response_model=GuardrailsOut)
async def delete_rule(organization_id: uuid.UUID, rule_id: uuid.UUID, version: Version, s: Signed = Depends(TENANT)) -> dict:
    tid = await _organization(s, organization_id)
    await rules.remove(s.db, s.actor, await rules.get(s.db, tid, organization_id, rule_id), version)
    await s.db.commit()
    s.db.expire_all()
    return await service.view(s.db, "organization", tid, organization_id)
