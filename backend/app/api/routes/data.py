"""The tenant's operational data: how much there is, and its deletion (app/services/purge.py)."""

import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.deps import Signed, require, tenant_of
from app.api.schemas import Out
from app.core.permissions import Perm
from app.services import purge

router = APIRouter(prefix="/api/v1/settings/data", tags=["data"])
ADMIN = require(Perm.SETTINGS_MANAGE)


class OrganizationDataOut(Out):
    id: uuid.UUID
    name: str
    alarms: int
    cases: int


class PurgeIn(BaseModel):
    organization_ids: list[uuid.UUID] | None = Field(default=None, min_length=1, max_length=1000)  # none: the whole tenant
    alarms: bool  # false: the cases only


class PurgedOut(Out):
    alarms: int
    cases: int


@router.get("", response_model=list[OrganizationDataOut])
async def data(s: Signed = Depends(ADMIN)) -> list:
    return await purge.counts(s.db, tenant_of(s))


@router.post("/purge", response_model=PurgedOut)
async def purge_data(body: PurgeIn, s: Signed = Depends(ADMIN)) -> purge.Purged:
    return await purge.purge(s.db, s.actor, tenant_of(s), body.organization_ids, alarms=body.alarms)
