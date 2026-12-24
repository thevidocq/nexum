"""Splunk ES notable events (findings in ES 8) as Nexum alarms: the fields of the `notable` macro's output."""

import ipaddress
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError

from app.connectors.base import Entity, InvalidRecord, NormalizedAlarm

URGENCIES = ("critical", "high", "medium", "low", "informational")
# The notable macro's fields that name an entity, and the Nexum entity type (src and dest can be a host or an IP).
ENTITY_FIELDS = (("user", "account"), ("src_user", "account"), ("dest_user", "account"), ("src", None),
                 ("src_ip", "ip"), ("dest", None), ("dest_ip", "ip"), ("dest_host", "host"), ("src_host", "host"),
                 ("file_hash", "file_hash"), ("url", "url"), ("process", "process"), ("query", "domain"))


def ts(value: Any) -> datetime | None:
    """Splunk times: epoch seconds (as text) or ISO 8601."""
    if value in (None, ""):
        return None
    try:
        return datetime.fromtimestamp(float(value), UTC)
    except (TypeError, ValueError, OverflowError, OSError):  # not a number, or a date no calendar has
        pass
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(UTC)
    except (ValueError, OverflowError) as exc:
        raise InvalidRecord(f"invalid time {value!r}") from exc


def updated_at(record: dict[str, Any]) -> datetime | None:
    """Last change: the later of the notable's time and its last review (status, owner, comment)."""
    times = [t for t in (ts(record.get("_time")), ts(record.get("review_time"))) if t]
    return max(times) if times else None


def _values(value: Any) -> list[str]:
    items = value if isinstance(value, list) else [value]
    return [str(x).strip() for x in items if x not in (None, "") and str(x).strip()]


def _kind(value: str) -> str:
    try:
        ipaddress.ip_address(value)
        return "ip"
    except ValueError:
        return "host"


def entities(record: dict[str, Any]) -> list[Entity]:
    out: list[Entity] = []
    seen: set[tuple[str, str]] = set()
    for name, kind in ENTITY_FIELDS:
        for v in _values(record.get(name)):
            typ = kind or _kind(v)
            if (typ, v.lower()) in seen:
                continue
            seen.add((typ, v.lower()))
            out.append(Entity(type=typ, value=v[:1000], details={"field": name}))
    return out[:200]


def closed(record: dict[str, Any]) -> bool:
    """A status that ends the review (reviewstatuses.conf `end = true`), or the default Closed (5)."""
    return str(record.get("status_end")).lower() == "true" or str(record.get("status")) == "5" \
        or str(record.get("status_label") or "").lower() == "closed"


def normalize(record: dict[str, Any], web_url: str | None) -> NormalizedAlarm:
    event_id = record.get("event_id")
    if not isinstance(event_id, str) or not event_id:
        raise InvalidRecord("notable without 'event_id'")
    urgency = str(record.get("urgency") or "").lower()
    if urgency not in URGENCIES:
        raise InvalidRecord(f"unknown urgency {record.get('urgency')!r}")
    updated = updated_at(record)
    if updated is None:
        raise InvalidRecord("notable without '_time'")
    created = ts(record.get("_time"))
    url = None
    if web_url:
        url = (f"{web_url.rstrip('/')}/en-US/app/SplunkEnterpriseSecuritySuite/incident_review"
               f"?earliest=0&latest=now&search=event_id%3D{event_id}")
    try:
        return NormalizedAlarm(
            external_id=event_id,
            external_ref=str(record.get("display_id") or "")[:100] or None,
            external_url=url,
            title=str(record.get("rule_title") or record.get("rule_name") or record.get("search_name") or "")
            .strip()[:500] or "(untitled)",
            description=record.get("rule_description") or None,
            source_severity=urgency,
            source_status=str(record.get("status_label") or record.get("status") or "")[:40] or None,
            source_closed=closed(record),
            rule_name=str(record.get("search_name") or record.get("rule_name") or "")[:300] or None,
            mitre_tactics=_values(record.get("annotations.mitre_attack.mitre_tactic"))[:20],
            mitre_techniques=_values(record.get("annotations.mitre_attack"))[:20],
            products=_values(record.get("security_domain"))[:20],
            entities=entities(record),
            first_event_at=ts(record.get("orig_time")) or created,
            last_event_at=created,
            source_created_at=created,
            source_updated_at=updated,
            raw=record,
        )
    except ValidationError as exc:
        raise InvalidRecord(str(exc)[:500]) from exc
