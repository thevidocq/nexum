"""UDM search: the text accepted for the investigation's queries, and events as rows."""

import re
from collections import Counter
from typing import Any

from app.connectors.base import InvalidQuery
from app.connectors.scope import ANY, bound, word

_NOT_UDM = re.compile(r"^\s*(select|with|insert|update|delete|search\s+index\s*=|index\s*=)\b", re.I)
_EVENT_TYPE = re.compile(r"""metadata\.event_type\s*=\s*"([A-Z_]+)\"""")
# `nocase` compares without case: an event type is the same one in any case.
_EVENT_NOCASE = re.compile(r"""metadata\.event_type\s*=\s*"([A-Za-z_]+)"\s+nocase""", re.I)
_STRING = r"\"(?:[^\"\\]|\\.)*\""
_REGEX = r"/(?:[^/\\\n]|\\.)*/"
_TOKEN = re.compile(rf"\s+|{_STRING}|{_REGEX}|[()]|[^\s()\"/]+|.", re.S)
MAX_COLUMNS = 40


def _terms(body: str) -> list[str]:
    """The search as conditions, AND, OR, NOT and parentheses; a function call stays in its condition."""
    out: list[str] = []
    depth = 0  # inside a function call
    for m in _TOKEN.finditer(body):
        token = word(m.group(0))
        if token.isspace():
            token = " "
        inside = bool(out) and out[-1] not in ("(", ")", "AND", "OR", "NOT")
        if depth or (token == "(" and inside and not out[-1].endswith(" ")):
            depth += (token == "(") - (token == ")")
            out[-1] += token
        elif token in ("(", ")", "AND", "OR", "NOT"):
            out.append(token)
        elif inside:
            out[-1] += token
        elif token != " ":
            out.append(token)
    return [t.strip() for t in out]


def _event_term(term: str) -> set[str]:
    found = _EVENT_TYPE.fullmatch(term) or _EVENT_NOCASE.fullmatch(term)
    return {found.group(1).upper()} if found else set()


def event_types(text: str) -> list[str]:
    """The event types a UDM search names (its "tables"), and ANY when it can return others; refuses text that is not a
    UDM search."""
    body = text.strip()
    if not body:
        raise InvalidQuery("The query is empty.")
    if _NOT_UDM.match(body) or re.match(r"^[A-Za-z_]\w*\s*\|", body):
        raise InvalidQuery(f"Not a UDM search: '{body[:40]}…' is not a UDM search. A UDM search is a condition on "
                           'UDM fields, e.g. metadata.event_type = "USER_LOGIN" AND principal.ip = "10.0.0.1". '
                           "Write the query as a UDM search, not SQL, KQL or SPL.")
    tokens = [t for t in (m.group(0) for m in _TOKEN.finditer(body)) if not t.startswith('"')]
    if any(t.startswith(("//", "/*")) or ("'" in t and not t.startswith("/")) for t in tokens):
        raise InvalidQuery("Write strings in double quotes, and no comments.")
    if "`" in body:
        raise InvalidQuery('Write strings in double quotes: "value".')
    camel = next((t for t in tokens if re.fullmatch(r"[a-z_0-9]+(\.\w+)+", t) and re.search(r"[a-z][A-Z]", t)
                  and not t.startswith("additional.")), None)
    if camel:
        raise InvalidQuery(f"A UDM search writes its fields in lower case with underscores: '{_field(camel)}', not '{camel}'.")
    if not re.search(r"[a-z_]+\.[a-z_.]+\s*(=|!=|>|<)", body):
        raise InvalidQuery('A UDM search compares UDM fields, e.g. principal.hostname = "HOST-01".')
    named = set(_EVENT_TYPE.findall(body)) | {t.upper() for t in _EVENT_NOCASE.findall(body)}
    # Bound to them whichever of AND and OR is read first.
    held = all(bound(_terms(body), _event_term, or_first=first) for first in (True, False))
    return sorted(named) if held else [*sorted(named), ANY]


def relative_time(text: str) -> str | None:
    """The first function of the search that gives the current time, outside strings."""
    found = re.search(r"\b(timestamp\.(?:current_seconds|now)|now)\s*\(", re.sub(r'"(?:[^"\\]|\\.)*"', '""', text))
    return f"{found.group(1)}()" if found else None


def _field(name: str) -> str:
    """The API answers in camelCase (`emailAddresses`); a search reads the same field as `email_addresses`."""
    return re.sub(r"(?<=[a-z0-9])([A-Z])", lambda m: f"_{m.group(1).lower()}", name)


def flatten(value: Any, prefix: str = "", out: dict[str, Any] | None = None) -> dict[str, Any]:
    """A UDM event as dotted fields, named as a search writes them (`principal.user.email_addresses`); lists of scalars
    joined, lists of objects by position 0. The names under `additional` are the customer's: they stay as they are."""
    out = {} if out is None else out
    if isinstance(value, dict):
        for k, v in value.items():
            name = k if prefix.split(".")[0] == "additional" else _field(k)
            flatten(v, f"{prefix}.{name}" if prefix else name, out)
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
    first = [c for c in ("metadata.event_timestamp", "metadata.event_type") if c in counts]
    columns = first + [c for c, _ in counts.most_common() if c not in first][: MAX_COLUMNS - len(first)]
    return columns, [[f.get(c) for c in columns] for f in flat]
