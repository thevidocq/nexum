"""The graphs of relations: what ties an alarm to the others of its organization, and the reputation of an indicator of an
alarm or of a case. (The graph of a case is built from the case itself.)"""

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
from app.services import alarm_relations
from app.services.alarm_queries import get_alarm

router = APIRouter(prefix="/api/v1", tags=["relations"])
READ = require(Perm.ALARM_READ)
USE = require(Perm.AI_USE)
VALUE = Query(min_length=1, max_length=1000)


class AskIn(BaseModel):
    value: str = Field(min_length=1, max_length=1000)


def _unknown() -> NotFound:
    return NotFound("entity_not_found", "No alarm here has this entity.")


@router.get("/alarms/{alarm_id}/relations")
async def relations_of_alarm(alarm_id: uuid.UUID, s: Signed = Depends(READ)) -> dict[str, Any]:
    return await alarm_relations.entities(s.db, s.actor, alarm_id)


@router.get("/alarms/{alarm_id}/relations/alarms")
async def alarms_of_entity(alarm_id: uuid.UUID, value: str = VALUE, s: Signed = Depends(READ)) -> dict[str, Any]:
    found = await alarm_relations.alarms_with(s.db, s.actor, alarm_id, value)
    if found is None:
        raise _unknown()
    return found


async def _has(s: Signed, alarms: list[uuid.UUID], value: str) -> None:
    """Only a value that is an entity of these alarms is looked up."""
    known = select(AlarmEntity.id).where(AlarmEntity.alarm_id.in_(alarms), AlarmEntity.value == value)
    if await s.db.scalar(known.limit(1)) is None:
        raise _unknown()


async def _of_case(s: Signed, case_id: uuid.UUID, value: str) -> tuple[uuid.UUID, list[uuid.UUID]]:
    case = await service.get_case(s.db, s.actor, case_id)
    alarms = list(await s.db.scalars(select(Alarm.id).where(Alarm.case_id == case.id)))
    await _has(s, alarms, value)
    return case.organization_id, alarms


async def _of_alarm(s: Signed, alarm_id: uuid.UUID, value: str) -> tuple[uuid.UUID, list[uuid.UUID]]:
    alarm = await get_alarm(s.db, s.actor, alarm_id)
    await _has(s, [alarm.id], value)
    return alarm.organization_id, [alarm.id]


async def _known(s: Signed, of: tuple[uuid.UUID, list[uuid.UUID]], value: str) -> dict[str, Any]:
    """What the investigations have already found; `can_ask`: an integration can be asked now."""
    organization_id, alarms = of
    return {"answers": await reputation.found(s.db, alarms, value),
            "can_ask": await reputation.available(s.db, organization_id, value)}


async def _asked(s: Signed, of: tuple[uuid.UUID, list[uuid.UUID]], value: str) -> dict[str, Any]:
    return {"answers": await reputation.ask(s.db, of[0], value), "can_ask": True}


@router.get("/cases/{case_id}/reputation")
async def known_in_case(case_id: uuid.UUID, value: str = VALUE, s: Signed = Depends(USE)) -> dict[str, Any]:
    return await _known(s, await _of_case(s, case_id, value), value)


@router.post("/cases/{case_id}/reputation")
async def ask_in_case(case_id: uuid.UUID, body: AskIn, s: Signed = Depends(USE)) -> dict[str, Any]:
    return await _asked(s, await _of_case(s, case_id, body.value), body.value)


@router.get("/alarms/{alarm_id}/reputation")
async def known_in_alarm(alarm_id: uuid.UUID, value: str = VALUE, s: Signed = Depends(USE)) -> dict[str, Any]:
    return await _known(s, await _of_alarm(s, alarm_id, value), value)


@router.post("/alarms/{alarm_id}/reputation")
async def ask_in_alarm(alarm_id: uuid.UUID, body: AskIn, s: Signed = Depends(USE)) -> dict[str, Any]:
    return await _asked(s, await _of_alarm(s, alarm_id, body.value), body.value)
