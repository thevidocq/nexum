"""How long the records of the imports and of the platform's problems are kept (docs/LOGGING.md, *Retention*).

Deleted by the scheduler every hour, in batches, each in its own transaction: a first run after months never holds a lock
for long. The audit log is not here: it is a chain, kept whole."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import InstrumentedAttribute

from app.core.db import session_scope
from app.models import ConnectorError, ConnectorRun, IngestQuarantine, PlatformEvent

BATCH = 1_000
MAX_BATCHES = 20  # of a table in one pass: the scheduler has other work; what is left goes at the next one


@dataclass(frozen=True)
class Kept:
    model: Any
    since: InstrumentedAttribute  # the time that counts
    days: int
    only: Any = None  # none: every row


KEPT = (
    Kept(ConnectorError, ConnectorError.ts, 30),
    Kept(ConnectorRun, ConnectorRun.started_at, 30, ConnectorRun.status != "running"),
    Kept(IngestQuarantine, IngestQuarantine.last_seen_at, 30),  # one the source still gives is still a problem
    Kept(PlatformEvent, PlatformEvent.ts, 90, PlatformEvent.resolved_at.is_not(None)),
)


async def purge(batch: int = BATCH) -> dict[str, int]:
    """Rows deleted, by table."""
    done: dict[str, int] = {}
    for k in KEPT:
        old = select(k.model.id).where(k.since < datetime.now(UTC) - timedelta(days=k.days),
                                       *([k.only] if k.only is not None else [])).limit(batch)
        total = 0
        for _ in range(MAX_BATCHES):
            async with session_scope("platform") as db:
                n = (await db.execute(delete(k.model).where(k.model.id.in_(old)))).rowcount or 0
                await db.commit()
            total += n
            if n < batch:
                break
        done[k.model.__tablename__] = total
    return done
