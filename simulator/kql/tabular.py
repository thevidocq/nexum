"""KQL tabular operators, each a function of the table so far and the text after the operator's name.

    where <condition>                        (also: filter)
    project [name =] expr, ...               project-away col, ...     project-rename new = old, ...
    extend [name =] expr, ...
    summarize [name =] agg(...), ... [by [name =] expr, ...]           (see `aggregates`; by bin(t, 1h) too)
    top N by expr [asc|desc] [nulls first|last]
    count
    distinct col, ... | *
    sort by expr [asc|desc] [nulls first|last], ...                    (also: order by; descending by default)
    take N                                   (also: limit)

Every name used must be a column of the table at that point (`Failed to resolve scalar expression named 'X'`).
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import cmp_to_key
from typing import Any

from simulator.kql import values
from simulator.kql.errors import KqlError, unresolved
from simulator.kql.parser import Expr, Parser, Scope

Row = dict[str, Any]


@dataclass
class Table:
    columns: list[str]
    rows: list[Row]


def _parser(table: Table, text: str, now: datetime) -> Parser:
    return Parser(text, Scope(set(table.columns), now))


def where(table: Table, text: str, now: datetime) -> Table:
    p = _parser(table, text, now)
    if p.done():
        raise KqlError("where needs a condition")
    cond = p.expr().fn
    p.end()
    return Table(table.columns, [r for r in table.rows if cond(r) is True])


def _items(table: Table, text: str, now: datetime, op: str) -> list[tuple[str, Expr]]:
    p = _parser(table, text, now)
    if p.done():
        raise KqlError(f"{op} needs at least one column")
    items = p.named_list()
    p.end()
    return items


def project(table: Table, text: str, now: datetime) -> Table:
    items = _items(table, text, now, "project")
    columns = list(dict.fromkeys(name for name, _ in items))
    return Table(columns, [{name: e.fn(r) for name, e in items} for r in table.rows])


def extend(table: Table, text: str, now: datetime) -> Table:
    items = _items(table, text, now, "extend")
    columns = list(dict.fromkeys([*table.columns, *(name for name, _ in items)]))
    return Table(columns, [{**r, **{name: e.fn(r) for name, e in items}} for r in table.rows])


def _names(table: Table, text: str, now: datetime, op: str) -> list[str]:
    p = _parser(table, text, now)
    names = [p.name()]
    while p.accept(","):
        names.append(p.name())
    p.end()
    for n in names:
        if n not in table.columns:
            raise unresolved(n)
    return names


def project_away(table: Table, text: str, now: datetime) -> Table:
    drop = set(_names(table, text, now, "project-away"))
    columns = [c for c in table.columns if c not in drop]
    return Table(columns, [{c: r.get(c) for c in columns} for r in table.rows])


def project_rename(table: Table, text: str, now: datetime) -> Table:
    p = _parser(table, text, now)
    renames: dict[str, str] = {}
    while True:
        new = p.name()
        p.expect("=")
        old = p.name()
        if old not in table.columns:
            raise unresolved(old)
        renames[old] = new
        if not p.accept(","):
            break
    p.end()
    columns = [renames.get(c, c) for c in table.columns]
    return Table(columns, [{renames.get(k, k): v for k, v in r.items()} for r in table.rows])


def summarize(table: Table, text: str, now: datetime) -> Table:
    p = _parser(table, text, now)
    aggs = []
    if not p.at("by"):
        while True:
            aggs.append(p.aggregate(p.assigned_name()))
            if not p.accept(","):
                break
    keys = p.named_list() if p.accept("by") else []
    p.end()
    if not aggs and not keys:
        raise KqlError("summarize needs an aggregation or a by clause")
    names = [n for n, _ in keys]
    groups: dict[tuple[Any, ...], tuple[list[Any], list[Row]]] = {}
    for r in table.rows:
        key_values = [e.fn(r) for _, e in keys]
        groups.setdefault(tuple(values.hashable(v) for v in key_values), (key_values, []))[1].append(r)
    if not keys and not groups:
        groups[()] = ([], [])  # summarize without by answers one row, also on no rows
    agg_columns = [c for a in aggs for c in a.columns(table.columns, names)]
    out = []
    for key_values, rows in groups.values():
        cells = [v for a in aggs for v in a.compute(rows, table.columns, names)]
        out.append({**dict(zip(names, key_values, strict=True)), **dict(zip(agg_columns, cells, strict=True))})
    return Table(list(dict.fromkeys([*names, *agg_columns])), out)


def _order_key(v: Any) -> tuple[int, Any]:
    if values.is_number(v):
        return 0, v
    if isinstance(v, datetime):
        return 1, values.to_datetime(v)
    if isinstance(v, timedelta):
        return 2, v
    if isinstance(v, bool):
        return 3, v
    return 4, values.text(v)


def _sort_spec(p: Parser) -> list[tuple[Callable[[Row], Any], bool, bool]]:
    """`expr [asc|desc] [nulls first|last], ...` → (value, descending, nulls first)."""
    out = []
    while True:
        fn = p.expr().fn
        desc = not p.accept("asc")
        if desc:
            p.accept("desc")
        nulls_first = not desc
        if p.accept("nulls"):
            nulls_first = p.at("first")
            if not p.accept("first", "last"):
                raise KqlError("nulls needs first or last")
        out.append((fn, desc, nulls_first))
        if not p.accept(","):
            return out


def _sorted(rows: list[Row], spec: list[tuple[Callable[[Row], Any], bool, bool]]) -> list[Row]:
    rows = list(rows)
    for fn, desc, nulls_first in reversed(spec):
        present = [r for r in rows if fn(r) is not None]
        missing = [r for r in rows if fn(r) is None]
        present.sort(key=cmp_to_key(lambda a, b, fn=fn: _cmp(_order_key(fn(a)), _order_key(fn(b)))), reverse=desc)
        rows = missing + present if nulls_first else present + missing
    return rows


def _cmp(a: tuple[int, Any], b: tuple[int, Any]) -> int:
    if a[0] != b[0]:
        return a[0] - b[0]
    return (a[1] > b[1]) - (a[1] < b[1])


def sort(table: Table, text: str, now: datetime) -> Table:
    p = _parser(table, text, now)
    p.expect("by")
    spec = _sort_spec(p)
    p.end()
    return Table(table.columns, _sorted(table.rows, spec))


def top(table: Table, text: str, now: datetime) -> Table:
    p = _parser(table, text, now)
    n = p.integer()
    p.expect("by")
    spec = _sort_spec(p)
    p.end()
    return Table(table.columns, _sorted(table.rows, spec)[:n])


def count(table: Table, text: str, now: datetime) -> Table:
    if text.strip():
        raise KqlError("count takes no arguments")
    return Table(["Count"], [{"Count": len(table.rows)}])


def distinct(table: Table, text: str, now: datetime) -> Table:
    if text.strip() == "*":
        items = [(c, Expr(lambda r, c=c: r.get(c), c)) for c in table.columns]
    else:
        items = _items(table, text, now, "distinct")
    seen, out = set(), []
    for r in table.rows:
        row = {name: e.fn(r) for name, e in items}
        key = tuple(values.hashable(v) for v in row.values())
        if key not in seen:
            seen.add(key)
            out.append(row)
    return Table(list(dict.fromkeys(name for name, _ in items)), out)


def take(table: Table, text: str, now: datetime) -> Table:
    p = _parser(table, text, now)
    n = p.integer()
    p.end()
    return Table(table.columns, table.rows[:n])


OPERATORS: dict[str, Callable[[Table, str, datetime], Table]] = {
    "where": where, "filter": where, "project": project, "project-away": project_away,
    "project-rename": project_rename, "extend": extend, "summarize": summarize, "top": top, "count": count,
    "distinct": distinct, "sort": sort, "order": sort, "take": take, "limit": take,
}
