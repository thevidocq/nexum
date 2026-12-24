"""The record of a guardrail that intervened, for its page: on which alarm, and what it stopped."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import emit
from app.guardrails.catalog import BY_KEY
from app.models import GuardrailEvent

KEPT = timedelta(days=180)
RULE = "rule"  # the guardrail of an organization's own rules


def record(db: AsyncSession, key: str, *, tenant_id: uuid.UUID, organization_id: uuid.UUID, alarm_id: uuid.UUID,
           detail: str | None = None, rule_id: uuid.UUID | None = None) -> None:
    """In the caller's transaction. `rule_id`: a rule of the organization (`key` is RULE)."""
    if key != RULE and not BY_KEY[key].counted:
        raise ValueError(f"the interventions of {key} are not counted")
    db.add(GuardrailEvent(tenant_id=tenant_id, organization_id=organization_id, alarm_id=alarm_id, guardrail=key, rule_id=rule_id,
                          detail=(detail or "")[:200] or None))
    emit("guardrail.intervened", guardrail=key, alarm_id=str(alarm_id))


async def purge(db: AsyncSession) -> int:
    """Scheduler (platform scope): interventions older than KEPT."""
    res = await db.execute(delete(GuardrailEvent).where(GuardrailEvent.created_at < datetime.now(UTC) - KEPT))
    await db.commit()
    return res.rowcount or 0
