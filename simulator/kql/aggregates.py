"""KQL aggregation functions of `summarize`, computed on the rows of one group.

    count()  countif(c)  dcount(x)  dcountif(x, c)  make_set(x[, max])  make_list(x[, max])  min(x)  max(x)
    sum(x)  avg(x)  take_any(x)  arg_max(x, * | col, ...)  arg_min(x, * | col, ...)

Default column names as in Log Analytics: `count_`, `countif_`, `dcount_x`, `set_x`, `list_x`, `min_x`,
`max_x`, `sum_x`, `avg_x`, `any_x`; `arg_max`/`arg_min` give the column of `x` and the other columns asked
(`*`: every input column but the `by` keys). Nulls are ignored, as in Log Analytics.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from functools import cmp_to_key
from typing import Any, Protocol

from simulator.kql import values
from simulator.kql.errors import KqlError

Row = dict[str, Any]


class Arg(Protocol):
    fn: Callable[[Row], Any]
    name: str | None


# name -> (fewest arguments, most arguments, default column prefix)
AGGREGATES: dict[str, tuple[int, int, str]] = {
    "count": (0, 0, "count_"), "countif": (1, 1, "countif_"), "dcount": (1, 2, "dcount_"),
    "dcountif": (2, 3, "dcountif_"), "make_set": (1, 2, "set_"), "make_list": (1, 2, "list_"),
    "min": (1, 1, "min_"), "max": (1, 1, "max_"), "sum": (1, 1, "sum_"), "avg": (1, 1, "avg_"),
    "take_any": (1, 1, "any_"), "any": (1, 1, "any_"), "arg_max": (1, 64, ""), "arg_min": (1, 64, ""),
}


@dataclass
class Aggregate:
    func: str
    args: list[Any]  # list[Arg]
    star: bool = False
    name: str | None = None

    def columns(self, inputs: list[str], keys: list[str]) -> list[str]:
        if self.func in ("arg_max", "arg_min"):
            first = self.name or self.args[0].name or "Column1"
            if self.star:
                return [first, *(c for c in inputs if c not in keys and c != first)]
            return [first, *(a.name or f"Column{i}" for i, a in enumerate(self.args[1:], 2))]
        if self.name:
            return [self.name]
        prefix = AGGREGATES[self.func][2]
        return [prefix if prefix.endswith("if_") or prefix == "count_" else prefix + (self.args[0].name or "")]

    def compute(self, rows: list[Row], inputs: list[str], keys: list[str]) -> list[Any]:
        if self.func in ("arg_max", "arg_min"):
            return self._arg(rows, inputs, keys)
        return [_SIMPLE[self.func](self, rows)]

    def _values(self, rows: list[Row], arg: int = 0) -> list[Any]:
        return [v for v in (self.args[arg].fn(r) for r in rows) if v is not None]

    def _limit(self, arg: int) -> int | None:
        if len(self.args) <= arg:
            return None
        n = values.to_number(self.args[arg].fn({}))
        if n is None:
            raise KqlError(f"{self.func}(): the size limit must be a number")
        return int(n)

    def _arg(self, rows: list[Row], inputs: list[str], keys: list[str]) -> list[Any]:
        cols = self.columns(inputs, keys)
        best, best_value, sign = None, None, 1 if self.func == "arg_max" else -1
        for r in rows:
            v = self.args[0].fn(r)
            c = values.compare(v, best_value) if best_value is not None else None
            if v is not None and (best is None or (c is not None and c * sign > 0)):
                best, best_value = r, v
        if best is None:
            return [None] * len(cols)
        if self.star:
            return [best_value, *(best.get(c) for c in cols[1:])]
        return [best_value, *(a.fn(best) for a in self.args[1:])]


def _distinct(items: list[Any]) -> list[Any]:
    seen, out = set(), []
    for v in items:
        k = values.hashable(v)
        if k not in seen:
            seen.add(k)
            out.append(v)
    return out


def _extreme(sign: int) -> Callable[[Aggregate, list[Row]], Any]:
    def pick(agg: Aggregate, rows: list[Row]) -> Any:
        items = agg._values(rows)  # noqa: SLF001 - same module
        if not items:
            return None
        ordered = sorted(items, key=cmp_to_key(lambda a, b: values.compare(a, b) or 0))
        return ordered[-1] if sign > 0 else ordered[0]
    return pick


def _numbers(agg: Aggregate, rows: list[Row]) -> list[Any]:
    items = agg._values(rows)  # noqa: SLF001 - same module
    if all(values.is_number(v) or isinstance(v, timedelta) for v in items):
        return items
    out = [values.to_number(v) for v in items]
    if any(n is None for n in out):
        raise KqlError(f"{agg.func}() needs numeric values")
    return out


def _sum(agg: Aggregate, rows: list[Row]) -> Any:
    items = _numbers(agg, rows)
    if not items:
        return None
    total = items[0]
    for v in items[1:]:
        total = total + v
    return total


def _avg(agg: Aggregate, rows: list[Row]) -> Any:
    items = _numbers(agg, rows)
    return sum(float(v) for v in items) / len(items) if items else None


def _where(agg: Aggregate, rows: list[Row], arg: int) -> list[Row]:
    return [r for r in rows if agg.args[arg].fn(r) is True]


_SIMPLE: dict[str, Callable[[Aggregate, list[Row]], Any]] = {
    "count": lambda a, rows: len(rows),
    "countif": lambda a, rows: len(_where(a, rows, 0)),
    "dcount": lambda a, rows: len(_distinct(a._values(rows))),  # noqa: SLF001
    "dcountif": lambda a, rows: len(_distinct(a._values(_where(a, rows, 1)))),  # noqa: SLF001
    "make_set": lambda a, rows: _distinct(a._values(rows))[: a._limit(1)],  # noqa: SLF001
    "make_list": lambda a, rows: a._values(rows)[: a._limit(1)],  # noqa: SLF001
    "min": _extreme(-1),
    "max": _extreme(1),
    "sum": _sum,
    "avg": _avg,
    "take_any": lambda a, rows: next(iter(a._values(rows)), None),  # noqa: SLF001
    "any": lambda a, rows: next(iter(a._values(rows)), None),  # noqa: SLF001
}
