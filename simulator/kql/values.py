"""KQL values: conversions, equality, ordering and arithmetic between the cell types of the simulated tables.

Cells are Python values: str, int, float, bool, datetime (always compared in UTC: a naive one is UTC),
timedelta, dict/list (dynamic) and None (null). Mixed comparisons follow Log Analytics where it matters:

- a number against a string that parses as a number compares as numbers (`ResultType != 0` excludes "0");
- a datetime against a string compares as datetimes when the string parses as one;
- otherwise two strings compare as text (case-sensitive); null never equals or orders against anything.
"""

import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any

from simulator.kql.errors import KqlError

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_INT = re.compile(r"[+-]?\d+")
_REAL = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")


def is_number(v: Any) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool)


def parse_datetime(raw: str) -> datetime | None:
    """`2026-12-16`, `2026-12-16T23:15:00Z`, `2026-12-16 23:15`, quoted or not; naive means UTC; `null` is null."""
    s = raw.strip().strip("\"'").strip()
    if s.lower() == "null":
        return None
    try:
        t = datetime.fromisoformat(s.replace("Z", "+00:00").replace("z", "+00:00"))
    except ValueError as exc:
        raise KqlError(f"invalid datetime literal: {raw!r}") from exc
    return t.replace(tzinfo=UTC) if t.tzinfo is None else t


def to_datetime(v: Any) -> datetime | None:
    if isinstance(v, datetime):
        return v.replace(tzinfo=UTC) if v.tzinfo is None else v
    if isinstance(v, str) and v.strip():
        try:
            return parse_datetime(v)
        except KqlError:
            return None
    return None


def to_number(v: Any) -> int | float | None:
    if is_number(v):
        return v
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, str):
        s = v.strip()
        if _INT.fullmatch(s):
            return int(s)
        if _REAL.fullmatch(s):
            return float(s)
    return None


def to_bool(v: Any) -> bool | None:
    if isinstance(v, bool):
        return v
    if is_number(v):
        return v != 0
    if isinstance(v, str) and v.strip().lower() in ("true", "false"):
        return v.strip().lower() == "true"
    return None


def format_timespan(d: timedelta) -> str:
    """KQL's `[-][d.]hh:mm:ss[.fffffff]`."""
    sign, d = ("-", -d) if d < timedelta(0) else ("", d)
    hours, rest = divmod(d.seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    days = f"{d.days}." if d.days else ""
    frac = f".{d.microseconds * 10:07d}" if d.microseconds else ""
    return f"{sign}{days}{hours:02d}:{minutes:02d}:{seconds:02d}{frac}"


def text(v: Any) -> str:
    """The value as `tostring()` renders it; null is the empty string."""
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, datetime):
        t = to_datetime(v).astimezone(UTC)  # type: ignore[union-attr]
        frac = f".{t.microsecond:06d}".rstrip("0") if t.microsecond else ""
        return t.strftime("%Y-%m-%dT%H:%M:%S") + frac + "Z"
    if isinstance(v, timedelta):
        return format_timespan(v)
    if isinstance(v, dict | list):
        return json.dumps(v, default=text, separators=(",", ":"))
    return str(v)


def hashable(v: Any) -> Any:
    """A key for grouping and distinct: dynamic values by their JSON text, datetimes in UTC."""
    if isinstance(v, dict | list):
        return ("dynamic", text(v))
    if isinstance(v, datetime):
        return to_datetime(v)
    return v


def _pair(left: Any, right: Any) -> tuple[Any, Any] | None:
    if left is None or right is None:
        return None
    if isinstance(left, datetime) or isinstance(right, datetime):
        a, b = to_datetime(left), to_datetime(right)
        return (a, b) if a is not None and b is not None else None
    if isinstance(left, timedelta) or isinstance(right, timedelta):
        return (left, right) if isinstance(left, timedelta) and isinstance(right, timedelta) else None
    if is_number(left) or is_number(right):
        a, b = to_number(left), to_number(right)
        return (a, b) if a is not None and b is not None else None
    if isinstance(left, bool) or isinstance(right, bool):
        a, b = to_bool(left), to_bool(right)
        return (a, b) if a is not None and b is not None else None
    if isinstance(left, str) or isinstance(right, str):
        return text(left), text(right)
    return hashable(left), hashable(right)


def equals(left: Any, right: Any) -> bool:
    pair = _pair(left, right)
    return pair is not None and pair[0] == pair[1]


def compare(left: Any, right: Any) -> int | None:
    """-1, 0 or 1; None when either side is null or the two cannot be ordered."""
    pair = _pair(left, right)
    if pair is None:
        return None
    try:
        return (pair[0] > pair[1]) - (pair[0] < pair[1])
    except TypeError:
        return None


def arithmetic(op: str, left: Any, right: Any) -> Any:
    """`+ - * / %` on numbers, datetimes and timespans; null in, null out."""
    if left is None or right is None:
        return None
    if isinstance(left, datetime):
        left = to_datetime(left)
    if isinstance(right, datetime):
        right = to_datetime(right)
    try:
        if op == "+":
            return left + right
        if op == "-":
            return left - right
        if op == "*":
            return left * right
        if right == 0 and is_number(right):
            return None
        if op == "/":
            if isinstance(left, int) and isinstance(right, int) and not isinstance(left, bool):
                return int(left / right)
            return left / right
        return left % right
    except TypeError as exc:
        raise KqlError(f"cannot apply '{op}' to {text(left)!r} and {text(right)!r}") from exc
