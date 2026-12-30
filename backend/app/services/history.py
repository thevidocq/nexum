"""What people and the platform decide about an alarm's investigation, in its timeline (the journal).

The audit log is the administrators' record of who did what; the timeline is where those who work on the alarm read it.
Every action here writes both, in the same transaction."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import JournalEntry
from app.services.context import Actor

PLATFORM = "Nexum"


def ai_failed(db: AsyncSession, run: Any, error_code: str | None, message: str = "") -> None:
    """An analysis that ended without a result: refused, failed, stopped, or lost with its worker."""
    record(db, run.tenant_id, run.alarm_id, "ai_analysis_failed", message, label="AI", run_id=str(run.id),
           error_code=error_code)


def record(db: AsyncSession, tenant_id: uuid.UUID, alarm_id: uuid.UUID, event: str, body: str = "", *,
           actor: Actor | None = None, label: str | None = None, **details: Any) -> None:
    """One entry. `body` is what was written (the reason, the request, the query's purpose), shown under the event;
    without an actor the platform is the author, or `label`."""
    db.add(JournalEntry(tenant_id=tenant_id, alarm_id=alarm_id, author_id=actor.user_id if actor else None,
                        author_label=label or (actor and (actor.name or actor.label)) or PLATFORM, type="mentis",
                        body=body, details={"event": event, **details}))
