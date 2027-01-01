"""The reputation of an indicator (IP address, domain, hash, URL) for the analyst who reads a case: what the
investigations of its alarms have already found, at no cost, and on request a new reading from the organization's threat
intelligence. The plugin says which values it takes (the pattern of its operations): the core names no product."""

import re
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.contract import INDICATOR, THREAT_INTEL, Connector
from app.integrations import instances
from app.models import InvestigationStep

MAX_STEPS = 500  # the latest lookups of the case's alarms


def _same(a: str, b: str) -> bool:
    return a.strip().rstrip(".").lower() == b.strip().rstrip(".").lower()


def operation_for(c: Connector, value: str) -> tuple[str, str] | None:
    """The operation of a threat intelligence plugin that takes this value, with its parameter."""
    for op in c.operations:
        required = [(name, p) for name, p in op.params.items() if p.required]
        if op.returns == INDICATOR and len(required) == 1:
            name, p = required[0]
            if p.pattern and len(value) <= p.max_length and re.fullmatch(p.pattern, value):
                return op.name, name
    return None


async def found(db: AsyncSession, alarm_ids: list[uuid.UUID], value: str) -> list[dict[str, Any]]:
    """The latest answer of each threat intelligence integration on this value, from the steps of the investigations."""
    steps = await db.scalars(select(InvestigationStep).where(
        InvestigationStep.alarm_id.in_(alarm_ids), InvestigationStep.kind == "lookup", InvestigationStep.status == "ok",
        InvestigationStep.data["type"].astext == THREAT_INTEL).order_by(InvestigationStep.created_at.desc()).limit(MAX_STEPS))
    out: dict[str, dict[str, Any]] = {}
    for s in steps:
        name = str(s.data.get("integration", ""))
        if name not in out and any(_same(str(v), value) for v in (s.data.get("args") or {}).values()):
            out[name] = {"integration": name, "product": s.data.get("product"), "records": s.data.get("records") or [],
                         "error": None, "at": s.created_at}
    return list(out.values())


async def available(db: AsyncSession, organization_id: uuid.UUID, value: str) -> bool:
    """Whether a threat intelligence integration in use takes this value."""
    return any(c.manifest.type == THREAT_INTEL and operation_for(c, value)
               for _, c in await instances.usable(db, organization_id))


async def ask(db: AsyncSession, organization_id: uuid.UUID, value: str) -> list[dict[str, Any]]:
    """Asks every threat intelligence integration that takes this value, now. One that fails says why."""
    out = []
    for inst, c in await instances.usable(db, organization_id):
        op = operation_for(c, value) if c.manifest.type == THREAT_INTEL else None
        if op is None:
            continue
        answer: dict[str, Any] = {"integration": inst.name, "product": c.manifest.label, "records": [], "error": None,
                                  "at": datetime.now(UTC)}
        try:
            records = await instances.run(db, inst, c, op[0], {op[1]: value}, purpose="analyst")
            answer["records"] = [instances.record_dict(r) for r in records]
        except instances.IntegrationFailed as e:
            answer["error"] = e.public
        out.append(answer)
    return out
