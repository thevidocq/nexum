"""KQL scalar functions of the emulation, applied to evaluated arguments.

    ago(span)  now([offset])  todatetime(x)  startofday(t)  bin(x, size)  floor(x, size)
    tostring(x)  toint(x)  tolong(x)  todouble(x)  toreal(x)  tobool(x)  tolower(s)  toupper(s)  strlen(s)
    strcat(a, ...)  substring(s, start[, length])  split(s, delimiter)  extract(regex, group, s)  trim(chars, s)
    isempty(x)  isnotempty(x)  isnull(x)  isnotnull(x)  not(b)  iff(c, a, b)  iif(c, a, b)  coalesce(a, ...)
    abs(x)  round(x[, digits])  parse_json(x)  todynamic(x)  array_length(a)

`dynamic([...])` is a literal, read by the parser. Any other function is refused with `KqlError`.
"""

import json
import math
import re
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from simulator.kql import values
from simulator.kql.errors import KqlError


def _ago(now: datetime, span: Any) -> datetime:
    if not isinstance(span, timedelta):
        raise KqlError("ago() needs a timespan such as 30m, 12h or 7d")
    return now - span


def _now(now: datetime, offset: Any = None) -> datetime:
    if offset is not None and not isinstance(offset, timedelta):
        raise KqlError("now() takes an optional timespan")
    return now + offset if offset is not None else now


def _bin(_now: datetime, value: Any, size: Any) -> Any:
    if value is None or size is None:
        return None
    if isinstance(value, datetime) and isinstance(size, timedelta) and size:
        t = values.to_datetime(value)
        return values.EPOCH + ((t - values.EPOCH) // size) * size  # type: ignore[operator]
    if isinstance(value, timedelta) and isinstance(size, timedelta) and size:
        return (value // size) * size
    v, s = values.to_number(value), values.to_number(size)
    if v is None or not s:
        raise KqlError("bin() needs a number, datetime or timespan and a non-zero bin size of the same kind")
    out = math.floor(v / s) * s
    return int(out) if isinstance(v, int) and isinstance(s, int) else out


def _toint(_now: datetime, v: Any) -> int | None:
    n = values.to_number(v)
    return int(n) if n is not None and math.isfinite(n) else None


def _todouble(_now: datetime, v: Any) -> float | None:
    n = values.to_number(v)
    return float(n) if n is not None else None


def _substring(_now: datetime, s: Any, start: Any, length: Any = None) -> str:
    t, a = values.text(s), max(int(values.to_number(start) or 0), 0)
    return t[a:] if length is None else t[a:a + int(values.to_number(length) or 0)]


def _extract(_now: datetime, pattern: Any, group: Any, s: Any) -> str | None:
    m = re.search(values.text(pattern), values.text(s))
    return m.group(int(values.to_number(group) or 0)) if m else None


def _parse_json(_now: datetime, v: Any) -> Any:
    if not isinstance(v, str):
        return v
    try:
        return json.loads(v)
    except ValueError:
        return v


def _startofday(_now: datetime, v: Any) -> datetime | None:
    t = values.to_datetime(v)
    return t.replace(hour=0, minute=0, second=0, microsecond=0) if t else None


def _iff(_now: datetime, cond: Any, a: Any, b: Any) -> Any:
    return a if cond is True else b


def _round(_now: datetime, v: Any, digits: Any = 0) -> Any:
    n = values.to_number(v)
    return None if n is None else round(n, int(values.to_number(digits) or 0))


def _trim(_now: datetime, chars: Any, s: Any) -> str:
    pattern = values.text(chars)
    return re.sub(rf"^(?:{pattern})+|(?:{pattern})+$", "", values.text(s))


def _array_length(_now: datetime, v: Any) -> int | None:
    return len(v) if isinstance(v, list) else None


def _not(_now: datetime, v: Any) -> bool | None:
    b = values.to_bool(v)
    return None if b is None else not b


def _one(fn: Callable[[Any], Any]) -> Callable[..., Any]:
    return lambda _now, v: fn(v)


# name -> (fewest arguments, most arguments, implementation(now, *arguments))
SCALAR: dict[str, tuple[int, int, Callable[..., Any]]] = {
    "ago": (1, 1, _ago),
    "now": (0, 1, _now),
    "todatetime": (1, 1, _one(values.to_datetime)),
    "startofday": (1, 1, _startofday),
    "bin": (2, 2, _bin),
    "floor": (2, 2, _bin),
    "tostring": (1, 1, _one(values.text)),
    "toint": (1, 1, _toint),
    "tolong": (1, 1, _toint),
    "todouble": (1, 1, _todouble),
    "toreal": (1, 1, _todouble),
    "tobool": (1, 1, _one(values.to_bool)),
    "tolower": (1, 1, _one(lambda v: values.text(v).lower())),
    "toupper": (1, 1, _one(lambda v: values.text(v).upper())),
    "strlen": (1, 1, _one(lambda v: len(values.text(v)))),
    "strcat": (1, 64, lambda _now, *a: "".join(values.text(x) for x in a)),
    "substring": (2, 3, _substring),
    "split": (2, 2, lambda _now, s, d: values.text(s).split(values.text(d))),
    "extract": (3, 3, _extract),
    "trim": (2, 2, _trim),
    "isempty": (1, 1, _one(lambda v: v is None or v == "")),
    "isnotempty": (1, 1, _one(lambda v: v is not None and v != "")),
    "isnull": (1, 1, _one(lambda v: v is None)),
    "isnotnull": (1, 1, _one(lambda v: v is not None)),
    "not": (1, 1, _not),
    "iff": (3, 3, _iff),
    "iif": (3, 3, _iff),
    "coalesce": (1, 64, lambda _now, *a: next((x for x in a if x is not None and x != ""), None)),
    "abs": (1, 1, _one(lambda v: None if values.to_number(v) is None else abs(values.to_number(v)))),  # type: ignore[arg-type]
    "round": (1, 2, _round),
    "parse_json": (1, 1, _parse_json),
    "todynamic": (1, 1, _parse_json),
    "array_length": (1, 1, _array_length),
}
