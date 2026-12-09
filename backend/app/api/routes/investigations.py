"""Investigations of an alarm by the agent: start one, read them with their trace."""

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends

from app.ai import runs
from app.api.deps import Signed, require
from app.api.schemas import Out
from app.core.permissions import Perm
from app.investigation import service

router = APIRouter(prefix="/api/v1", tags=["investigations"])


class StepOut(Out):
    seq: int
    kind: str
    status: str
    data: dict[str, Any]
    created_at: datetime


class InvestigationOut(Out):
    id: uuid.UUID
    trigger: str
    status: str
    mode: str
    result: dict[str, Any] | None
    error_code: str | None
    error_message: str | None
    input_tokens: int
    output_tokens: int
    requested_label: str
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    steps: list[StepOut] = []


@router.get("/alarms/{alarm_id}/investigations", response_model=list[InvestigationOut])
async def list_investigations(alarm_id: uuid.UUID, s: Signed = Depends(require(Perm.ALARM_READ))) -> list[InvestigationOut]:
    if not s.actor.can(Perm.AI_USE):
        return []
    return [InvestigationOut.model_validate(run).model_copy(update={"steps": [StepOut.model_validate(x) for x in steps]})
            for run, steps in await service.list_with_steps(s.db, s.actor, alarm_id)]


@router.post("/alarms/{alarm_id}/investigations", response_model=InvestigationOut, status_code=201)
async def start_investigation(alarm_id: uuid.UUID, s: Signed = Depends(require(Perm.AI_USE))) -> InvestigationOut:
    run = await service.start(s.db, s.actor, alarm_id)
    await s.db.commit()
    await runs.enqueue(run.id)
    return InvestigationOut.model_validate(run)
