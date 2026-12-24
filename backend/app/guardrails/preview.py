"""Which alarms of the last 30 days the conditions of a rule would have touched, before the rule exists."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import standing
from app.guardrails import matching
from app.models import AiRun, Alarm

DAYS = 30
MAX_READ = 20_000  # the newest alarms read
BATCH = 1_000
SHOWN = 10


async def _outcomes(db: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, str | None]:
    """The outcome of each alarm's latest verdict."""
    rows = await db.execute(select(AiRun.alarm_id, AiRun.result["verdict"]["outcome"].astext).distinct(AiRun.alarm_id).where(
        AiRun.alarm_id.in_(ids), AiRun.kind == "investigation", AiRun.status == "succeeded", standing.counts())
        .order_by(AiRun.alarm_id, AiRun.created_at.desc()))
    return {a: o for a, o in rows.all()}


def _matching(matcher: matching.Matcher, facts: dict[uuid.UUID, matching.Facts]) -> set[uuid.UUID]:
    return {i for i, f in facts.items() if matcher(f)}


async def preview(db: AsyncSession, organization_id: uuid.UUID, conditions: list[dict[str, Any]]) -> dict[str, Any]:
    checked = matching.clean(conditions)
    matcher = matching.Matcher(checked)
    since = datetime.now(UTC) - timedelta(days=DAYS)
    ids = list((await db.scalars(select(Alarm.id).where(Alarm.organization_id == organization_id, Alarm.created_at >= since)
                                 .order_by(Alarm.created_at.desc(), Alarm.id).limit(MAX_READ))).all())
    count, shown = 0, []
    on_outcome = any(c["field"] == "outcome" for c in checked)
    for i in range(0, len(ids), BATCH):
        part = ids[i:i + BATCH]
        alarms = (await db.execute(select(Alarm.id, Alarm.severity, Alarm.base_severity, Alarm.rule_name, Alarm.title,
                                          Alarm.external_ref, Alarm.created_at).where(Alarm.id.in_(part))
                                   .order_by(Alarm.created_at.desc(), Alarm.id))).all()
        outcomes = await _outcomes(db, part) if on_outcome else None
        facts = await matching.facts_of(db, list(alarms), outcomes)
        found = await asyncio.to_thread(_matching, matcher, facts)  # many values on many alarms take time
        for a in alarms:
            if a.id in found:
                count += 1
                if len(shown) < SHOWN:
                    shown.append({"alarm_id": str(a.id), "ref": a.external_ref, "title": a.title, "detail": None,
                                  "at": a.created_at})
    return {"count": count, "alarms": shown}
