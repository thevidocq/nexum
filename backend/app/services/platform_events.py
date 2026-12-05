"""Platform events: operational facts people must see (Service status, notifications).

A problem is opened once per (component, event) and stays open until resolved; opening it again while
open does not duplicate it.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import events
from app.models import PlatformEvent


async def open_problem(db: AsyncSession, component: str, event: str, message: str, *,
                       tenant_id: uuid.UUID | None = None, details: dict[str, Any] | None = None) -> PlatformEvent:
    ev = events.get(event)
    existing = await db.scalar(select(PlatformEvent).where(
        PlatformEvent.component == component, PlatformEvent.event == event, PlatformEvent.resolved_at.is_(None)))
    if existing is not None:
        return existing
    rec = PlatformEvent(tenant_id=tenant_id, component=component, severity=_severity(ev.level), event=event,
                        message=message, details=details)
    db.add(rec)
    await db.flush()
    return rec


async def note(db: AsyncSession, component: str, event: str, message: str, *,
               tenant_id: uuid.UUID | None = None, details: dict[str, Any] | None = None) -> PlatformEvent:
    """An informational fact, created resolved (startup, migration applied, chain verified)."""
    ev = events.get(event)
    rec = PlatformEvent(tenant_id=tenant_id, component=component, severity=_severity(ev.level), event=event,
                        message=message, details=details, resolved_at=datetime.now(UTC))
    db.add(rec)
    await db.flush()
    return rec


async def resolve(db: AsyncSession, component: str, event: str) -> int:
    res = await db.execute(update(PlatformEvent).where(
        PlatformEvent.component == component, PlatformEvent.event == event, PlatformEvent.resolved_at.is_(None)
    ).values(resolved_at=datetime.now(UTC)))
    return res.rowcount or 0


def _severity(level: str) -> str:
    return "info" if level == "debug" else level
