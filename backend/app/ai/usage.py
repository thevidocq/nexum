"""How much of the model an organization and its tenant have used, against their limits (docs/DESIGN.md, *Usage limits*).

Each level is counted on its own: an organization's analyses and tokens against its value, and those of all the tenant's
organizations against the tenant's. The stricter one stops; a platform maximum holds for both."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import settings as ai_settings
from app.models import AiRequest, AiRun

# Failures before any work: they never count against the hourly limit.
NOT_COUNTED = ("ai_limit_hourly", "ai_limit_tokens", "retired", "organization_excluded", "alarm_closed")
HOUR = timedelta(hours=1)


@dataclass(frozen=True)
class Exceeded:
    code: str       # the run's error code
    guardrail: str
    used: int
    until: datetime | None  # when there is room again; none: never (a limit of 0)


async def _hour(db: AsyncSession, limit: int, besides: AiRun | None, *of: Any) -> Exceeded | None:
    # Started in the last hour, and not refused before any work: a refused run counting would keep the others out for as
    # long as alarms arrive faster than the limit.
    counted = (*of, AiRun.started_at >= datetime.now(UTC) - HOUR, *([AiRun.id != besides.id] if besides else []),
               # Of those running, the ones that began before the run asking: two that begin together would each count the
               # other, and both be refused the last place.
               *([or_(AiRun.status != "running", tuple_(AiRun.started_at, AiRun.id) < (besides.started_at, besides.id))]
                 if besides and besides.started_at else []),
               or_(AiRun.error_code.is_(None), AiRun.error_code.not_in(NOT_COUNTED)))
    used = await db.scalar(select(func.count()).select_from(AiRun).where(*counted)) or 0
    if used < limit:
        return None
    # The hour is a moving one: there is room when the run that fills the last place leaves it.
    last = await db.scalar(select(AiRun.started_at).where(*counted).order_by(AiRun.started_at.desc())
                           .offset(limit - 1).limit(1)) if limit else None
    return Exceeded("ai_limit_hourly", "analyses_per_hour", used, last + HOUR if last else None)


async def _day(db: AsyncSession, limit: int, *of: Any) -> Exceeded | None:
    if not limit:  # no daily limit
        return None
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    used = await db.scalar(select(func.coalesce(func.sum(AiRequest.input_tokens + AiRequest.output_tokens), 0)).where(
        *of, AiRequest.created_at >= today)) or 0
    return Exceeded("ai_limit_tokens", "tokens_per_day", used, today + timedelta(days=1)) if used >= limit else None


async def exceeded(db: AsyncSession, tenant_id: uuid.UUID, organization_id: uuid.UUID, *, besides: AiRun | None = None,
                   analyses: bool = True) -> Exceeded | None:
    """The limit reached now, the organization's first. `besides`: the run asking; `analyses` False: only the tokens."""
    own = (await ai_settings.resolve(db, tenant_id, organization_id)).values["limits"]
    whole = (await ai_settings.resolve(db, tenant_id)).values["limits"]
    found = [await _hour(db, own["analyses_per_hour"], besides, AiRun.organization_id == organization_id),
             await _hour(db, whole["analyses_per_hour"], besides, AiRun.tenant_id == tenant_id)] if analyses else []
    found += [await _day(db, own["tokens_per_day"], AiRequest.organization_id == organization_id),
              await _day(db, whole["tokens_per_day"], AiRequest.tenant_id == tenant_id)]
    reached = [x for x in found if x is not None]
    # Waiting for one to have room while another has none would only ask again: the one that takes longest.
    return max(reached, key=lambda x: x.until or datetime.max.replace(tzinfo=UTC)) if reached else None
