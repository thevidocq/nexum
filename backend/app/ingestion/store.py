"""Storing a page of normalised alarms: idempotent upsert, entities, journal, cursor — one transaction.

Guarantees (docs/RELIABILITY.md, *Ingestion*):
- the same source record stored twice updates, never duplicates: unique (connector_id, external_id);
- an older or identical version never overwrites a newer one: the upsert only applies when the source's
  last-change time is newer, or equal with different content;
- the connector cursor advances in the same transaction as the alarms it covers;
- handling fields (state, owner, outcome) are never touched by the source.
"""

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, literal_column, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.cases import duplicates
from app.cases.locks import cases_of, lock_cases, lock_rows
from app.cases.membership import refresh
from app.connectors.base import Entity, NormalizedAlarm
from app.core.logging import emit
from app.guardrails import rules
from app.guardrails.matching import Facts
from app.models import Alarm, AlarmEntity, Case, Connector, ConnectorState, IngestQuarantine, JournalEntry

SEVERITY_RANK = {"critical": 4, "high": 3, "medium": 2, "low": 1}
MAX_RAW_BYTES = 1_000_000


@dataclass
class Existing:
    id: uuid.UUID
    source_updated_at: datetime
    source_status: str | None
    severity: str
    first_event_at: datetime | None = None
    last_event_at: datetime | None = None


@dataclass
class PageResult:
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    filtered: int = 0
    quarantined: int = 0
    newest_created_lag_ms: int | None = None
    created_ids: list[uuid.UUID] = field(default_factory=list)
    updated_ids: list[uuid.UUID] = field(default_factory=list)


def content_hash(a: NormalizedAlarm) -> str:
    data = a.model_dump(mode="json", exclude={"entities_read"})  # how it was read, not what it is
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def cap_json(data: dict[str, Any] | None) -> dict[str, Any] | None:
    """Keep stored payloads bounded: a huge record is replaced by a marker with its size."""
    if data is None:
        return None
    size = len(json.dumps(data, default=str))
    return data if size <= MAX_RAW_BYTES else {"_truncated": True, "_size_bytes": size}


def map_severity(connector: Connector, source_severity: str, default_map: dict[str, str]) -> str:
    return (connector.severity_map or {}).get(source_severity) or default_map.get(source_severity) or "low"


async def existing_for(db: AsyncSession, connector_id: uuid.UUID, external_ids: list[str]) -> dict[str, Existing]:
    if not external_ids:
        return {}
    rows = (await db.execute(
        select(Alarm.external_id, Alarm.id, Alarm.source_updated_at, Alarm.source_status, Alarm.severity,
               Alarm.first_event_at, Alarm.last_event_at)
        .where(Alarm.connector_id == connector_id, Alarm.external_id.in_(external_ids))
    )).all()
    return {r.external_id: Existing(*tuple(r)[1:]) for r in rows}


def _record_key(external_id: str | None, payload: dict[str, Any] | None) -> str:
    if external_id:
        return "id:" + external_id[:200]
    canonical = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(canonical.encode()).hexdigest()


async def quarantine(db: AsyncSession, connector: Connector, run_id: uuid.UUID, external_id: str | None, error: str,
                     payload: dict[str, Any] | None) -> bool:
    """Keep a record that could not be normalised. True when it is new; a record already kept (read again by the
    overlap, or returned by the source on every poll) counts one more occurrence and is not a new failure."""
    new = await db.scalar(insert(IngestQuarantine).values(
        tenant_id=connector.tenant_id, connector_id=connector.id, run_id=run_id,
        external_id=external_id[:200] if external_id else None, error=error[:2000],
        payload=cap_json(payload), record_key=_record_key(external_id, payload))
        .on_conflict_do_update(index_elements=["connector_id", "record_key"], set_={
            "occurrences": IngestQuarantine.occurrences + 1, "last_seen_at": func.now(), "run_id": run_id,
            "error": error[:2000]})
        .returning(literal_column("xmax = 0")))
    if new:
        emit("connector.record.quarantined", connector_id=connector.id, external_id=external_id, reason=error[:200])
    return bool(new)


async def _stored_entities(db: AsyncSession, alarm_id: uuid.UUID) -> list[Entity]:
    rows = await db.scalars(select(AlarmEntity).where(AlarmEntity.alarm_id == alarm_id).order_by(AlarmEntity.id))
    return [Entity(type=e.type, value=e.value, details=e.details) for e in rows]


async def store_page(db: AsyncSession, connector: Connector, default_map: dict[str, str], alarms: list[NormalizedAlarm],
                     existing: dict[str, Existing], cursor: str | None, result: PageResult) -> None:
    """Upsert the page's alarms and advance the cursor. The caller commits."""
    now = datetime.now(UTC)
    min_rank = SEVERITY_RANK[connector.min_severity]
    floors = await rules.active(db, connector.organization_id, rules.MIN_SEVERITY)
    # The stored alarms of the page, with their cases, in the one lock order (app/cases/locks.py): an analyst who
    # approves or closes them meanwhile waits, never a deadlock.
    stored = [existing[a.external_id].id for a in alarms if a.external_id in existing]
    # And those the new alarms may repeat (app.cases.duplicates locks them when it marks one, which joins their case).
    repeated = await duplicates.may_repeat(db, connector, [a for a in alarms if a.external_id not in existing])
    await lock_cases(db, await cases_of(db, [*stored, *repeated]))
    await lock_rows(db, [*stored, *repeated])
    changed_cases: set[uuid.UUID] = set()
    for a in alarms:
        if not a.entities_read and a.external_id in existing:  # the source could not give them now: those stored stay
            a = a.model_copy(update={"entities": await _stored_entities(db, existing[a.external_id].id)})
        mapped = map_severity(connector, a.source_severity, default_map)
        # Raised before the import filter: an alarm a rule makes severe is never left out for its severity.
        severity, raised_by = rules.raised(floors, Facts(mapped, a.rule_name or a.title,
                                                         [(e.type, e.value) for e in a.entities]))
        known = existing.get(a.external_id)
        if known is None and (SEVERITY_RANK[severity] < min_rank or (a.source_closed and not connector.import_closed)):
            result.filtered += 1
            continue
        values = dict(
            tenant_id=connector.tenant_id, organization_id=connector.organization_id, connector_id=connector.id,
            source_type=connector.type, external_id=a.external_id, external_ref=a.external_ref,
            external_url=a.external_url, title=a.title, description=a.description, severity=severity,
            base_severity=mapped if raised_by is not None else None,
            source_severity=a.source_severity, source_status=a.source_status, rule_name=a.rule_name,
            mitre_tactics=a.mitre_tactics, mitre_techniques=a.mitre_techniques, products=a.products,
            first_event_at=a.first_event_at, last_event_at=a.last_event_at, source_created_at=a.source_created_at,
            source_updated_at=a.source_updated_at, content_hash=content_hash(a), raw=cap_json(a.raw),
            state="new", version=1, id=uuid.uuid4(), created_at=now, updated_at=now,
        )
        stmt = insert(Alarm).values(**values)
        ex = stmt.excluded
        source_fields = ("external_ref", "external_url", "title", "description", "severity", "base_severity", "source_severity",
                         "source_status", "rule_name", "mitre_tactics", "mitre_techniques", "products",
                         "first_event_at", "last_event_at", "source_created_at", "source_updated_at", "content_hash",
                         "raw")
        stmt = stmt.on_conflict_do_update(
            index_elements=[Alarm.connector_id, Alarm.external_id],
            set_={**{f: getattr(ex, f) for f in source_fields if f != "raw" or a.entities_read},
                  "updated_at": now, "version": Alarm.version + 1},
            where=or_(Alarm.source_updated_at < ex.source_updated_at,
                      (Alarm.source_updated_at == ex.source_updated_at) & (Alarm.content_hash != ex.content_hash)),
        ).returning(Alarm.id, (literal_column("xmax") == 0).label("inserted"), Alarm.case_id)
        row = (await db.execute(stmt)).first()
        if row is None:  # stored version is the same or newer
            result.unchanged += 1
            continue
        alarm_id, inserted = row.id, row.inserted
        await db.execute(delete(AlarmEntity).where(AlarmEntity.alarm_id == alarm_id))
        for e in a.entities:
            db.add(AlarmEntity(tenant_id=connector.tenant_id, alarm_id=alarm_id, type=e.type, value=e.value,
                               details=e.details))
        if raised_by is not None and (inserted or known is None or SEVERITY_RANK[known.severity] < SEVERITY_RANK[severity]):
            rules.record(db, raised_by, rules.MIN_SEVERITY, tenant_id=connector.tenant_id,
                         organization_id=connector.organization_id, alarm_id=alarm_id)
            db.add(_system_entry(connector, alarm_id, "ingestion",
                                 f"Severity raised from {mapped} to {severity} by the rule {raised_by.name}",
                                 {"event": "rule_severity", "rule": raised_by.name, "from": mapped, "to": severity}))
        if inserted:
            result.created += 1
            result.created_ids.append(alarm_id)
            lag = int((now - (a.source_created_at or a.source_updated_at)).total_seconds() * 1000)
            result.newest_created_lag_ms = lag if result.newest_created_lag_ms is None else min(lag, result.newest_created_lag_ms)
            db.add(_system_entry(connector, alarm_id, "ingestion", f"Imported from {connector.name}",
                                 {"event": "imported", "connector": connector.name, "ref": a.external_ref}))
            emit("alarm.created", alarm_id=alarm_id, connector_id=connector.id, source=connector.type, severity=severity)
        else:
            result.updated += 1
            result.updated_ids.append(alarm_id)
            if row.case_id is not None and known is not None and (
                    (known.severity, known.first_event_at, known.last_event_at)
                    != (severity, a.first_event_at, a.last_event_at)):
                changed_cases.add(row.case_id)
            if known is not None and known.source_status != a.source_status:
                db.add(_system_entry(connector, alarm_id, "ingestion",
                                     f"Status in {connector.name}: {known.source_status} -> {a.source_status}",
                                     {"event": "source_status", "connector": connector.name,
                                      "from": known.source_status, "to": a.source_status}))
            emit("alarm.updated_from_source", alarm_id=alarm_id, connector_id=connector.id)
    if changed_cases:
        await db.flush()  # the new entities, which name the cases
    for case_id in sorted(changed_cases):  # a case has the highest severity and the time window of its alarms
        case = await db.get(Case, case_id)
        if case is not None:
            await refresh(db, case)
    if cursor is not None:
        # Never ahead of now: a change dated in the future (a wrong clock at the source) would hide those that follow.
        limit = now.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        cursor = min(cursor, limit)
        await db.execute(update(ConnectorState).where(
            ConnectorState.connector_id == connector.id,
            or_(ConnectorState.cursor.is_(None), ConnectorState.cursor < cursor, ConnectorState.cursor > limit),
        ).values(cursor=cursor))


def _system_entry(connector: Connector, alarm_id: uuid.UUID, type_: str, body: str, details: dict) -> JournalEntry:
    """A journal entry written by the system. `details.event` lets the UI show it in the reader's language."""
    return JournalEntry(tenant_id=connector.tenant_id, alarm_id=alarm_id, author_id=None,
                        author_label=f"connector:{connector.name}", type=type_, body=body, details=details)
