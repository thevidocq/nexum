"""SOAR playbooks of the alarm's organization: list them, start one (approved by the analyst), follow the starts."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Header, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.api.deps import Signed, require
from app.core.permissions import Perm
from app.services import idempotency
from app.soar import playbooks
from app.sync import outbox

router = APIRouter(prefix="/api/v1", tags=["playbooks"])
RUN = require(Perm.PLAYBOOK_RUN)


class PlaybookRunIn(BaseModel):
    integration_id: uuid.UUID
    playbook_id: str = Field(min_length=1, max_length=300)
    playbook_name: str = Field(default="", max_length=300)


class VersionIn(BaseModel):
    version: int


@router.get("/alarms/{alarm_id}/playbooks")
async def list_playbooks(alarm_id: uuid.UUID, s: Signed = Depends(RUN)) -> list[dict[str, Any]]:
    """The playbooks offered by the organization's SOAR integrations (read live from each SOAR)."""
    return await playbooks.available(s.db, s.actor, alarm_id)


@router.get("/alarms/{alarm_id}/playbook-runs")
async def list_runs(alarm_id: uuid.UUID, s: Signed = Depends(require(Perm.ALARM_READ))) -> list[dict[str, Any]]:
    return await playbooks.runs(s.db, s.actor, alarm_id)


@router.post("/alarms/{alarm_id}/playbook-runs", status_code=201)
async def start_playbook(alarm_id: uuid.UUID, body: PlaybookRunIn, request: Request,
                         idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
                         s: Signed = Depends(RUN)) -> Response:
    """Start a playbook on the alarm: queued in the outbox, started by a worker within seconds. With an
    `Idempotency-Key`, a request sent again (its answer was lost) never starts it twice."""
    key = idempotency.check_key(idempotency_key)
    sig = idempotency.signature("POST", request.url.path, body)
    if key and (stored := await idempotency.lookup(s.db, s.user.id, key, sig)):
        return JSONResponse(stored[1], status_code=stored[0])
    item = await playbooks.request(s.db, s.actor, alarm_id, body.integration_id, body.playbook_id.strip(),
                                   body.playbook_name)
    out = jsonable_encoder(playbooks.view(item))
    if key:
        await idempotency.store(s.db, s.user.id, s.actor.tenant_id, key, sig, 201, out)
    await s.db.commit()
    return JSONResponse(out, status_code=201)


@router.post("/alarms/{alarm_id}/playbook-runs/{item_id}/resend", status_code=204)
async def resend_playbook(alarm_id: uuid.UUID, item_id: uuid.UUID, body: VersionIn, s: Signed = Depends(RUN)) -> Response:
    """Start again a playbook that failed (the analyst checked in the SOAR that it did not start)."""
    await playbooks.get_run(s.db, s.actor, alarm_id, item_id)
    await outbox.resend(s.db, s.actor, alarm_id, item_id, body.version, "playbook_run")
    await s.db.commit()
    return Response(status_code=204)
