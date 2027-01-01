"""SPL values: numbers written as text, comparison, the multivalue fields (lists) and the times.

Cells are str, int, float, bool, list (multivalue) and None (the field is not in the event). `_time` is a number of
seconds while a search runs, as in Splunk, and a date when it is shown."""

import fnmatch
import re
from datetime import UTC, datetime, timedelta
from typing import Any

from simulator.spl.errors import SplError

_NUMBER = re.compile(r"\s*[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?\s*")
_SPAN = re.compile(r"(\d*)\s*([A-Za-z]+)")
_UNITS = {"s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1, "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60,
          "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600, "d": 86400, "day": 86400, "days": 86400,
          "w": 604800, "week": 604800, "weeks": 604800}
_MODIFIER = re.compile(r"([+-]\d*[a-z]+)?(?:@([a-z]+))?")


def number(v: Any) -> int | float | None:
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, int | float):
        return v
    if isinstance(v, str) and _NUMBER.fullmatch(v):
        f = float(v)
        return int(f) if re.fullmatch(r"\s*[+-]?\d+\s*", v) else f
    return None


def text(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "True" if v else "False"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, list):
        return "\n".join(text(x) for x in v)
    return str(v)


def each(v: Any) -> list[Any]:
    """The values of a field: none, one or many."""
    return [] if v is None else v if isinstance(v, list) else [v]


def one_or_many(items: list[Any]) -> Any:
    return None if not items else items[0] if len(items) == 1 else items


def compare(a: Any, b: Any) -> int | None:
    """-1, 0, 1 as numbers when both are, else as text; None when one is missing."""
    if a is None or b is None:
        return None
    x, y = number(a), number(b)
    if x is None or y is None:
        x, y = text(a), text(b)  # type: ignore[assignment]
    return (x > y) - (x < y)  # type: ignore[operator]


def order(v: Any) -> tuple[int, Any]:
    """The key of a sort: numbers, then text."""
    first = next(iter(each(v)), None)
    n = number(first)
    return (0, n) if n is not None else (1, text(first).lower())


def wildcard(value: Any, pattern: str) -> bool:
    """Case-insensitive; only * is a wildcard: brackets and ? are literal (a [nexum:<id>] marker is no class)."""
    literal = re.sub(r"([\[\]?])", r"[\1]", pattern.lower())
    return fnmatch.fnmatchcase(text(value).lower(), literal)


def span(raw: str) -> int:
    """Seconds of `5m`, `1h`, `1d`, ..."""
    m = _SPAN.fullmatch(raw.strip())
    if not m or m.group(2).lower() not in _UNITS:
        raise SplError(f"invalid time span '{raw}'")
    return int(m.group(1) or 1) * _UNITS[m.group(2).lower()]


def to_seconds(v: Any) -> float | None:
    """A time as the emulation stores it (an ISO date) or already in seconds."""
    if isinstance(v, datetime):
        return v.timestamp()
    n = number(v)
    if n is not None:
        return n
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def shown_time(v: Any) -> Any:
    n = number(v)
    if n is None:
        return v
    return datetime.fromtimestamp(n, UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "+00:00"


def strftime(v: Any, layout: str) -> str | None:
    n = number(v)
    if n is None:
        return None
    t = datetime.fromtimestamp(n, UTC)
    layout = re.sub(r"%[369]?[NQ]", f"{t.microsecond // 1000:03d}", layout).replace("%F", "%Y-%m-%d").replace("%T", "%H:%M:%S")
    return t.strftime(layout.replace("%s", str(int(n))))


def strptime(v: Any, layout: str) -> float | None:
    layout = re.sub(r"%[369]?[NQ]", "%f", layout).replace("%F", "%Y-%m-%d").replace("%T", "%H:%M:%S")
    try:
        t = datetime.strptime(text(v), layout)
    except ValueError:
        return None
    return (t if t.tzinfo else t.replace(tzinfo=UTC)).timestamp()


def relative(at: Any, modifier: str) -> float | None:
    """relative_time(): `-1h`, `-1d@d`, `@h`."""
    n, m = number(at), _MODIFIER.fullmatch(modifier.strip())
    if n is None or not m or not modifier.strip():
        return None
    t = datetime.fromtimestamp(n, UTC)
    if m.group(1):
        t += (1 if m.group(1)[0] == "+" else -1) * timedelta(seconds=span(m.group(1)[1:]))
    if m.group(2):
        size = span(m.group(2))
        if size == 604800:
            t = t.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=(t.weekday() + 1) % 7)
        else:
            t = datetime.fromtimestamp(t.timestamp() // size * size, UTC)
    return t.timestamp()
