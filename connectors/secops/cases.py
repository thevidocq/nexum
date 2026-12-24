"""Google SecOps cases (Chronicle API, SOAR cases) as Nexum alarms."""

from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError

from app.connectors.base import Entity, InvalidRecord, NormalizedAlarm

PRIORITIES = ("PRIORITY_CRITICAL", "PRIORITY_HIGH", "PRIORITY_MEDIUM", "PRIORITY_LOW", "PRIORITY_INFO")
# SOAR entity types (involved entities of the case's alerts) → Nexum entity types.
ENTITY_TYPES = {"USERUNIQNAME": "account", "USER": "account", "HOSTNAME": "host", "HOST": "host",
                "ADDRESS": "ip", "IP": "ip", "FILEHASH": "file_hash", "HASH": "file_hash",
                "DESTINATIONURL": "url", "URL": "url", "PROCESS": "process", "DOMAIN": "domain",
                "EMAILSUBJECT": "email_subject", "FILENAME": "file", "MACADDRESS": "mac"}


def ms(value: Any) -> datetime | None:
    """Chronicle times: milliseconds since the epoch (as text or a number), or RFC 3339."""
    if value in (None, ""):
        return None
    try:
        return datetime.fromtimestamp(int(value) / 1000, UTC)
    except (TypeError, ValueError, OverflowError, OSError):  # not a number, or a date no calendar has
        pass
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(UTC)
    except (ValueError, OverflowError) as exc:
        raise InvalidRecord(f"invalid time {value!r}") from exc


def case_id(record: dict[str, Any]) -> str:
    """The case number: the last part of its resource name."""
    name = record.get("name")
    if not isinstance(name, str) or "/cases/" not in name:
        raise InvalidRecord("case without 'name'")
    return name.rsplit("/", 1)[-1]


def entities(items: list[dict[str, Any]]) -> list[Entity]:
    out: list[Entity] = []
    seen: set[tuple[str, str]] = set()
    for e in items:
        value = str(e.get("identifier") or e.get("entityIdentifier") or "").strip()
        kind = str(e.get("type") or e.get("entityType") or "").upper()
        if not value:
            continue
        typ = ENTITY_TYPES.get(kind, kind.lower()[:32] or "other")
        if (typ, value.lower()) in seen:
            continue
        seen.add((typ, value.lower()))
        out.append(Entity(type=typ, value=value[:1000], details={"kind": kind} if kind else None))
    return out[:200]


def normalize(record: dict[str, Any], console_url: str | None) -> NormalizedAlarm:
    number = case_id(record)
    priority = record.get("priority")
    if priority not in PRIORITIES:
        raise InvalidRecord(f"unknown priority {priority!r}")
    updated = ms(record.get("updateTime"))
    if updated is None:
        raise InvalidRecord("case without 'updateTime'")
    created = ms(record.get("createTime"))
    status = str(record.get("status") or "")
    url = f"{console_url.rstrip('/')}/cases/{number}" if console_url else None
    try:
        return NormalizedAlarm(
            external_id=number,
            external_ref=f"#{number}",
            external_url=url,
            title=str(record.get("displayName") or "").strip()[:500] or "(untitled)",
            description=record.get("description") or None,
            source_severity=priority,
            source_status=(status or str(record.get("stage") or ""))[:40] or None,
            source_closed=status == "CLOSED",
            rule_name=str(record.get("displayName") or "")[:300] or None,
            products=[str(p.get("displayName") or p.get("name") or "") for p in record.get("products") or []
                      if isinstance(p, dict)][:20],
            entities=entities([e for e in record.get("_entities") or [] if isinstance(e, dict)]),
            first_event_at=created,
            last_event_at=created,
            source_created_at=created,
            source_updated_at=updated,
            raw={k: v for k, v in record.items() if k != "_entities"} | {"entities": record.get("_entities") or []},
        )
    except ValidationError as exc:
        raise InvalidRecord(str(exc)[:500]) from exc
