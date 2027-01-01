"""The reputation of an indicator of a case, for the page of its relations."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import Signed, require
from app.cases import service
from app.core.errors import NotFound
from app.core.permissions import Perm
from app.integrations import reputation
from app.models import Alarm, AlarmEntity

router = APIRouter(prefix="/api/v1", tags=["cases"])
USE = require(Perm.AI_USE)


class AskIn(BaseModel):
    value: str = Field(min_length=1, max_length=1000)


async def _about(s: Signed, case_id: uuid.UUID, value: str) -> tuple[uuid.UUID, list[uuid.UUID]]:
    """The organization and the alarms of the case, when the value is one of their entities: no other is looked up."""
    case = await service.get_case(s.db, s.actor, case_id)
    alarms = list(await s.db.scalars(select(Alarm.id).where(Alarm.case_id == case.id)))
    known = await s.db.scalar(select(AlarmEntity.id).where(AlarmEntity.alarm_id.in_(alarms), AlarmEntity.value == value).limit(1))
    if known is None:
        raise NotFound("entity_not_found", "No alarm of this case has this entity.")
    return case.organization_id, alarms


@router.get("/cases/{case_id}/reputation")
async def known_reputation(case_id: uuid.UUID, value: str = Query(min_length=1, max_length=1000),
                           s: Signed = Depends(USE)) -> dict[str, Any]:
    """What the investigations have already found; `can_ask`: an integration can be asked now."""
    organization_id, alarms = await _about(s, case_id, value)
    return {"answers": await reputation.found(s.db, alarms, value),
            "can_ask": await reputation.available(s.db, organization_id, value)}


@router.post("/cases/{case_id}/reputation")
async def ask_reputation(case_id: uuid.UUID, body: AskIn, s: Signed = Depends(USE)) -> dict[str, Any]:
    organization_id, _ = await _about(s, case_id, body.value)
    return {"answers": await reputation.ask(s.db, organization_id, body.value), "can_ask": True}
