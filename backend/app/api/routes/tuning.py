"""Detection tuning proposals: repeated false positives of a rule, and the exclusion Nexum proposes for it."""

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.api.deps import Signed, require
from app.core.permissions import Perm
from app.models import Connector, Organization
from app.tuning import service

router = APIRouter(prefix="/api/v1", tags=["tuning"])


class DecisionIn(BaseModel):
    decision: Literal["accepted", "dismissed"]
    version: int
    note: str | None = Field(default=None, max_length=2000)
    exclusion: str | None = Field(default=None, max_length=4000)


@router.get("/tuning")
async def list_proposals(status: Literal["open", "accepted", "dismissed", "all"] = Query("open"),
                         s: Signed = Depends(require(Perm.ALARM_READ))) -> list[dict[str, Any]]:
    return await service.list_proposals(s.db, s.actor, status)


@router.post("/tuning/{proposal_id}/decision")
async def decide(proposal_id: uuid.UUID, body: DecisionIn, s: Signed = Depends(require(Perm.ALARM_HANDLE))) -> dict[str, Any]:
    p = await service.decide(s.db, s.actor, proposal_id, body.decision, body.version, body.note, body.exclusion)
    org = await s.db.get(Organization, p.organization_id)
    conn = await s.db.get(Connector, p.connector_id)
    out = service.view(p, org.name if org else None, conn.name if conn else None)
    await s.db.commit()
    return out
