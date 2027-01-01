"""The functions of `eval` and `where`, applied to evaluated arguments (now, *arguments). `if`, `case`, `validate`,
`coalesce`, `mvfilter` and `searchmatch` read their arguments themselves: they are in `expressions.py`."""

import ipaddress
import math
import re
from collections.abc import Callable
from typing import Any
from urllib.parse import unquote

from simulator.spl import cells
from simulator.spl.errors import SplError

Fn = tuple[int, int, Callable[..., Any]]


def regex(pattern: Any) -> re.Pattern[str]:
    """A PCRE pattern as Python writes it: named groups differ."""
    try:
        return re.compile(re.sub(r"\(\?<(?![=!])", "(?P<", cells.text(pattern)))
    except re.error as exc:
        raise SplError(f"the regex '{pattern}' is invalid: {exc}") from exc


def _like(v: Any, pattern: Any) -> bool:
    rx = "".join(".*" if c == "%" else "." if c == "_" else re.escape(c) for c in cells.text(pattern))
    return re.fullmatch(rx, cells.text(v), re.S) is not None


def _cidr(net: Any, ip: Any) -> bool:
    try:
        network = ipaddress.ip_network(cells.text(net), strict=False)
    except ValueError as exc:
        raise SplError(f"cidrmatch: '{net}' is not a network") from exc
    try:
        return ipaddress.ip_address(cells.text(ip)) in network
    except ValueError:
        return False


def _num(name: str, fn: Callable[..., Any]) -> Callable[..., Any]:
    def call(_now: float, *args: Any) -> Any:
        ns = [cells.number(a) for a in args]
        return None if any(n is None for n in ns) else fn(*ns)
    return call


def _text(fn: Callable[[str], Any]) -> Callable[..., Any]:
    return lambda _now, v: None if v is None else cells.one_or_many([fn(cells.text(x)) for x in cells.each(v)])


def _substr(_now: float, v: Any, start: Any, length: Any = None) -> str | None:
    if v is None:
        return None
    t, a = cells.text(v), int(cells.number(start) or 1)
    a = a - 1 if a > 0 else max(len(t) + a, 0)
    return t[a:] if length is None else t[a:a + int(cells.number(length) or 0)]


def _replace(_now: float, v: Any, pattern: Any, by: Any) -> Any:
    if v is None:
        return None
    rx, with_ = regex(pattern), re.sub(r"\\(\d)", r"\\g<\1>", cells.text(by))
    return cells.one_or_many([rx.sub(with_, cells.text(x)) for x in cells.each(v)])


def _round(v: float, digits: int = 0) -> int | float:
    return round(v, int(digits)) if digits else math.floor(v + 0.5)


def _tostring(_now: float, v: Any, how: Any = None) -> str | None:
    n = cells.number(v)
    if how == "duration" and n is not None:
        days, rest = divmod(int(n), 86400)
        return (f"{days}+" if days else "") + f"{rest // 3600:02d}:{rest % 3600 // 60:02d}:{rest % 60:02d}"
    if how == "commas" and n is not None:
        return f"{n:,.2f}" if isinstance(n, float) else f"{n:,}"
    if how == "hex" and n is not None:
        return hex(int(n))
    return None if v is None else cells.text(v)


def _tonumber(_now: float, v: Any, base: Any = 10) -> Any:
    if int(cells.number(base) or 10) == 10:
        return cells.number(v)
    try:
        return int(cells.text(v), int(cells.number(base) or 10))
    except ValueError:
        return None


def _mvindex(_now: float, v: Any, start: Any, end: Any = None) -> Any:
    items, a = cells.each(v), int(cells.number(start) or 0)
    if end is None:
        return items[a] if -len(items) <= a < len(items) else None
    b = int(cells.number(end) or 0)
    a, b = a + len(items) if a < 0 else a, b + len(items) if b < 0 else b
    return cells.one_or_many(items[max(a, 0):b + 1])


def _mvfind(_now: float, v: Any, pattern: Any) -> int | None:
    rx = regex(pattern)
    return next((i for i, x in enumerate(cells.each(v)) if rx.search(cells.text(x))), None)


def _extreme(sign: int) -> Callable[..., Any]:
    def pick(_now: float, *args: Any) -> Any:
        items = sorted((x for a in args for x in cells.each(a)), key=cells.order)
        return None if not items else items[-1] if sign > 0 else items[0]
    return pick


def _typeof(_now: float, v: Any) -> str:
    return "Invalid" if v is None else "Boolean" if isinstance(v, bool) else "Number" if isinstance(v, int | float) else "String"


def _strip(side: str) -> Callable[..., Any]:
    def strip(_now: float, v: Any, chars: Any = None) -> str | None:
        return None if v is None else getattr(cells.text(v), side)(None if chars is None else cells.text(chars))
    return strip


# name: (fewest arguments, most arguments, function)
FUNCTIONS: dict[str, Fn] = {
    "isnull": (1, 1, lambda _n, v: v is None),
    "isnotnull": (1, 1, lambda _n, v: v is not None),
    "null": (0, 0, lambda _n: None),
    "nullif": (2, 2, lambda _n, a, b: None if cells.compare(a, b) == 0 else a),
    "true": (0, 0, lambda _n: True),
    "false": (0, 0, lambda _n: False),
    "isnum": (1, 1, lambda _n, v: cells.number(v) is not None),
    "isint": (1, 1, lambda _n, v: isinstance(cells.number(v), int)),
    "isstr": (1, 1, lambda _n, v: v is not None and cells.number(v) is None),
    "typeof": (1, 1, _typeof),
    "len": (1, 1, lambda _n, v: None if v is None else len(cells.text(v))),
    "lower": (1, 1, _text(str.lower)),
    "upper": (1, 1, _text(str.upper)),
    "urldecode": (1, 1, _text(unquote)),
    "substr": (2, 3, _substr),
    "replace": (3, 3, _replace),
    "trim": (1, 2, _strip("strip")),
    "ltrim": (1, 2, _strip("lstrip")),
    "rtrim": (1, 2, _strip("rstrip")),
    "match": (2, 2, lambda _n, v, p: any(regex(p).search(cells.text(x)) for x in cells.each(v))),
    "like": (2, 2, lambda _n, v, p: any(_like(x, p) for x in cells.each(v))),
    "cidrmatch": (2, 2, lambda _n, net, ip: any(_cidr(net, x) for x in cells.each(ip))),
    "tostring": (1, 2, _tostring),
    "tonumber": (1, 2, _tonumber),
    "round": (1, 2, _num("round", _round)),
    "floor": (1, 1, _num("floor", math.floor)),
    "ceiling": (1, 1, _num("ceiling", math.ceil)),
    "ceil": (1, 1, _num("ceil", math.ceil)),
    "abs": (1, 1, _num("abs", abs)),
    "exact": (1, 1, _num("exact", lambda v: v)),
    "sqrt": (1, 1, _num("sqrt", lambda v: math.sqrt(v) if v >= 0 else None)),
    "pow": (2, 2, _num("pow", lambda a, b: a ** b)),
    "min": (1, 64, _extreme(-1)),
    "max": (1, 64, _extreme(1)),
    "now": (0, 0, lambda now: int(now)),
    "time": (0, 0, lambda now: now),
    "relative_time": (2, 2, lambda _n, t, m: cells.relative(t, cells.text(m))),
    "strftime": (2, 2, lambda _n, t, f: cells.strftime(t, cells.text(f))),
    "strptime": (2, 2, lambda _n, t, f: None if t is None else cells.strptime(t, cells.text(f))),
    "split": (2, 2, lambda _n, v, d: None if v is None else cells.text(v).split(cells.text(d)) if d else list(cells.text(v))),
    "mvcount": (1, 1, lambda _n, v: len(cells.each(v)) or None),
    "mvindex": (2, 3, _mvindex),
    "mvjoin": (2, 2, lambda _n, v, d: None if v is None else cells.text(d).join(cells.text(x) for x in cells.each(v))),
    "mvappend": (1, 64, lambda _n, *a: cells.one_or_many([x for v in a for x in cells.each(v)])),
    "mvdedup": (1, 1, lambda _n, v: cells.one_or_many(list(dict.fromkeys(cells.each(v))))),
    "mvsort": (1, 1, lambda _n, v: cells.one_or_many(sorted(cells.each(v), key=cells.text))),
    "mvfind": (2, 2, _mvfind),
}
