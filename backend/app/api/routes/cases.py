"""Cases: correlated alarms of one organization."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.api.deps import Signed, require
from app.cases import service
from app.core.permissions import Perm
from app.investigation.service import summaries
from app.models import Organization

router = APIRouter(prefix="/api/v1", tags=["cases"])
READ = require(Perm.ALARM_READ)
HANDLE = require(Perm.ALARM_HANDLE)


class VersionIn(BaseModel):
    version: int


class MergeIn(BaseModel):
    version: int
    other_id: uuid.UUID
    other_version: int


class AddIn(BaseModel):
    version: int
    alarm_id: uuid.UUID


def _alarm(a, inv: dict | None) -> dict[str, Any]:
    return {"id": str(a.id), "ref": a.external_ref, "title": a.title, "severity": a.severity, "state": a.state,
            "outcome": a.outcome, "rule_name": a.rule_name, "created_at": a.created_at, "investigation": inv}


async def _detail(s: Signed, case) -> dict[str, Any]:
    org = await s.db.get(Organization, case.organization_id)
    alarms = await service.case_alarms(s.db, case.id)
    found = await summaries(s.db, [a.id for a in alarms]) if s.actor.can(Perm.AI_USE) else {}
    return {**service.view(case, org.name if org else None),
            "alarms": [_alarm(a, found.get(a.id)) for a in alarms]}


@router.get("/cases")
async def list_cases(all: bool = Query(False), s: Signed = Depends(READ)) -> list[dict[str, Any]]:
    """Cases with at least one open alarm (all=true: every case), most recently changed first."""
    return await service.list_cases(s.db, s.actor, open_only=not all)


@router.get("/cases/{case_id}")
async def get_case(case_id: uuid.UUID, s: Signed = Depends(READ)) -> dict[str, Any]:
    return await _detail(s, await service.get_case(s.db, s.actor, case_id))


@router.post("/cases/{case_id}/alarms/{alarm_id}/detach")
async def detach(case_id: uuid.UUID, alarm_id: uuid.UUID, body: VersionIn, s: Signed = Depends(HANDLE)) -> dict[str, Any]:
    case = await service.detach(s.db, s.actor, case_id, alarm_id, body.version)
    out = await _detail(s, case) if case else {"dissolved": True}
    await s.db.commit()
    return out


@router.post("/cases/{case_id}/alarms")
async def add_alarm(case_id: uuid.UUID, body: AddIn, s: Signed = Depends(HANDLE)) -> dict[str, Any]:
    case = await service.add_alarm(s.db, s.actor, case_id, body.alarm_id, body.version)
    out = await _detail(s, case)
    await s.db.commit()
    return out


@router.post("/cases/{case_id}/merge")
async def merge(case_id: uuid.UUID, body: MergeIn, s: Signed = Depends(HANDLE)) -> dict[str, Any]:
    case = await service.merge(s.db, s.actor, case_id, body.other_id, body.version, body.other_version)
    out = await _detail(s, case)
    await s.db.commit()
    return out
