"""The functions of `stats`, `eventstats`, `streamstats`, `chart`, `timechart`, `top`: computed on the events of a group."""

import re
import statistics
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from simulator.spl import cells
from simulator.spl.errors import SplError
from simulator.spl.expressions import compile_expression

Row = dict[str, Any]
_CALL = re.compile(r"([A-Za-z_]\w*)(\s*\()?")
_AS = re.compile(r"""\s+as\s+(?:"([^"]+)"|'([^']+)'|([\w.:*{}@-]+))""", re.I)
_PERCENTILE = re.compile(r"(?:p|perc|exactperc|upperperc)(\d{1,2})")


def _numbers(vs: list[Any]) -> list[int | float]:
    return [n for v in vs if (n := cells.number(v)) is not None]


def _distinct(vs: list[Any]) -> list[Any]:
    return list(dict.fromkeys(cells.text(v) for v in vs))


def _picked(pick: Callable[[list[Any]], Any]) -> Callable[[list[Any]], Any]:
    return lambda vs: pick(vs) if vs else None


def _of_numbers(fn: Callable[[list[Any]], Any]) -> Callable[[list[Any]], Any]:
    return lambda vs: fn(ns) if (ns := _numbers(vs)) else None


def _percentile(p: int) -> Callable[[list[Any]], Any]:
    return _of_numbers(lambda ns: sorted(ns)[min(len(ns) - 1, int(len(ns) * p / 100))])


# The values are in the order of the events, the newest first.
FUNCTIONS: dict[str, Callable[[list[Any]], Any]] = {
    "count": len,
    "dc": lambda vs: len(_distinct(vs)),
    "values": lambda vs: cells.one_or_many(sorted(_distinct(vs))),
    "list": lambda vs: cells.one_or_many(vs[:100]),
    "min": _picked(lambda vs: min(vs, key=cells.order)),
    "max": _picked(lambda vs: max(vs, key=cells.order)),
    "sum": _of_numbers(sum),
    "avg": _of_numbers(lambda ns: sum(ns) / len(ns)),
    "range": _of_numbers(lambda ns: max(ns) - min(ns)),
    "median": _of_numbers(statistics.median),
    "stdev": _of_numbers(lambda ns: statistics.stdev(ns) if len(ns) > 1 else 0),
    "var": _of_numbers(lambda ns: statistics.variance(ns) if len(ns) > 1 else 0),
    "mode": _picked(lambda vs: statistics.mode(cells.text(v) for v in vs)),
    "first": _picked(lambda vs: vs[0]),
    "last": _picked(lambda vs: vs[-1]),
}
_SAME = {"c": "count", "distinct_count": "dc", "estdc": "dc", "mean": "avg"}
_BY_TIME = ("earliest", "latest", "earliest_time", "latest_time")


@dataclass
class Aggregate:
    function: str
    label: str                      # as written: dc(src)
    field: str | None = None        # none: of count alone, or of eval(...)
    test: Callable[[Row], Any] | None = None
    name: str | None = None

    @property
    def column(self) -> str:
        return self.name or self.label

    def expand(self, columns: list[str]) -> list["Aggregate"]:
        """`values(*) as *`: one for each column."""
        if not self.field or "*" not in self.field:
            return [self]
        out = []
        for c in columns:
            if cells.wildcard(c, self.field) and not c.startswith("_"):
                label = f"{self.label.split('(')[0]}({c})"
                out.append(Aggregate(self.function, label, c, None, self.name.replace("*", c) if self.name else None))
        return out

    def compute(self, rows: list[Row]) -> Any:
        if self.test is not None:
            found = [v for r in rows if (v := self.test(r)) is not None and v is not False]
        elif self.field is None:
            return len(rows)
        else:
            if self.function in _BY_TIME:
                return self._by_time(rows)
            found = [v for r in rows for v in cells.each(r.get(self.field)) if v != ""]
        return self._function()(found)

    def _function(self) -> Callable[[list[Any]], Any]:
        m = _PERCENTILE.fullmatch(self.function)
        return _percentile(int(m.group(1))) if m else FUNCTIONS[self.function]

    def _by_time(self, rows: list[Row]) -> Any:
        found = [(t, v) for r in rows if (t := cells.number(r.get("_time"))) is not None
                 for v in cells.each(r.get(str(self.field))) if v != ""]
        if not found:
            return None
        at, value = (min if self.function.startswith("earliest") else max)(found, key=lambda x: x[0])
        return at if self.function.endswith("_time") else value


def _closing(text: str, start: int) -> int:
    depth, quote, i = 0, "", start
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == "\\":
                i += 1
            elif ch == quote:
                quote = ""
        elif ch in "\"'":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise SplError("unbalanced parentheses")


def parse(text: str, now: float) -> tuple[list[Aggregate], str]:
    """The functions at the start of a text, and what follows them (`by …`)."""
    out: list[Aggregate] = []
    while text.strip(" ,\n\t"):
        text = text.lstrip(" ,\n\t")
        if re.match(r"(by|over)\b", text, re.I):
            break
        m = _CALL.match(text)
        name = _SAME.get(m.group(1).lower(), m.group(1).lower()) if m else ""
        if not m or not (name in FUNCTIONS or name in _BY_TIME or _PERCENTILE.fullmatch(name)):
            raise SplError(f"the function '{m.group(1) if m else text[:20]}' is not supported by the simulator in statistics")
        field, test, end = None, None, m.end()
        if m.group(2):
            close = _closing(text, m.end() - 1)
            inner, end = text[m.end():close].strip(), close + 1
            if re.match(r"eval\s*\(", inner, re.I):
                test = compile_expression(inner[inner.index("(") + 1:_closing(inner, inner.index("("))], now)
            else:
                field = inner.strip("\"'") or None
        if name != "count" and field is None and test is None:
            raise SplError(f"{m.group(1)}() needs a field")
        label = re.sub(r"\s+", "", text[:end]) if m.group(2) and (field or test) else "count"
        alias = _AS.match(text, end)
        out.append(Aggregate(name, label, field, test, next(g for g in alias.groups() if g) if alias else None))
        text = text[alias.end() if alias else end:]
    if not out:
        raise SplError("a function is missing, such as count or dc(field)")
    return out, text


def grouped(rows: list[Row], by: list[str]) -> list[tuple[tuple[Any, ...], list[Row]]]:
    """The events by their values of `by`, in order; an event without one of the fields is in no group."""
    groups: dict[tuple[str, ...], tuple[tuple[Any, ...], list[Row]]] = {}
    for r in rows:
        keys: list[tuple[Any, ...]] = [()]
        for c in by:
            keys = [(*k, v) for k in keys for v in cells.each(r.get(c)) if v != ""]
        for k in keys:
            groups.setdefault(tuple(cells.text(x) for x in k), (k, []))[1].append(r)
    return sorted(groups.values(), key=lambda g: [cells.order(x) for x in g[0]])
