"""UDM search: the text accepted for the investigation's queries, and events as rows."""

import re
from collections import Counter
from typing import Any

from app.connectors.base import InvalidQuery

_NOT_UDM = re.compile(r"^\s*(select|with|insert|update|delete|search\s+index\s*=|index\s*=)\b", re.I)
_EVENT_TYPE = re.compile(r"""metadata\.event_type\s*=\s*"([A-Z_]+)\"""")
MAX_COLUMNS = 40


def event_types(text: str) -> list[str]:
    """The event types a UDM search names (its "tables"); refuses text that is not a UDM search."""
    body = text.strip()
    if not body:
        raise InvalidQuery("The query is empty.")
    if _NOT_UDM.match(body) or re.match(r"^[A-Za-z_]\w*\s*\|", body):
        raise InvalidQuery(f"Not a UDM search: '{body[:40]}…' is not a UDM search. A UDM search is a condition on "
                           'UDM fields, e.g. metadata.event_type = "USER_LOGIN" AND principal.ip = "10.0.0.1". '
                           "Write the query as a UDM search, not SQL, KQL or SPL.")
    if not re.search(r"[a-z_]+\.[a-z_.]+\s*(=|!=|>|<)", body):
        raise InvalidQuery('A UDM search compares UDM fields, e.g. principal.hostname = "HOST-01".')
    return sorted(set(_EVENT_TYPE.findall(body)))


def relative_time(text: str) -> str | None:
    """The first function of the search that gives the current time, outside strings."""
    found = re.search(r"\b(timestamp\.(?:current_seconds|now)|now)\s*\(", re.sub(r'"(?:[^"\\]|\\.)*"', '""', text))
    return f"{found.group(1)}()" if found else None


def flatten(value: Any, prefix: str = "", out: dict[str, Any] | None = None) -> dict[str, Any]:
    """A UDM event as dotted fields (`principal.ip`); lists of scalars joined, lists of objects by position 0."""
    out = {} if out is None else out
    if isinstance(value, dict):
        for k, v in value.items():
            flatten(v, f"{prefix}.{k}" if prefix else k, out)
    elif isinstance(value, list):
        if value and all(not isinstance(x, dict | list) for x in value):
            out[prefix] = ", ".join(str(x) for x in value)
        elif value:
            flatten(value[0], prefix, out)
    elif value not in (None, ""):
        out[prefix] = value
    return out


def rows(events: list[dict[str, Any]]) -> tuple[list[str], list[list[Any]]]:
    """Events as a table: the fields present in most events first, at most MAX_COLUMNS."""
    flat = [flatten((e or {}).get("udm") or {}) for e in events]
    counts = Counter(k for f in flat for k in f)
    first = [c for c in ("metadata.eventTimestamp", "metadata.eventType") if c in counts]
    columns = first + [c for c, _ in counts.most_common() if c not in first][: MAX_COLUMNS - len(first)]
    return columns, [[f.get(c) for c in columns] for f in flat]
