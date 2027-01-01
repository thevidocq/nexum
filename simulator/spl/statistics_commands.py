"""The commands that count: stats, eventstats, streamstats, chart, timechart, top, rare, transaction."""

import re
from collections import Counter, defaultdict, deque
from typing import Any

from simulator.spl import aggregates, cells
from simulator.spl.arguments import fields, options, split_by, whole, yes
from simulator.spl.errors import SplError
from simulator.spl.table import Row, Table

OTHER, NULL, MOST_BUCKETS = "OTHER", "NULL", 10_000


def _parsed(rest: str, t: Table) -> tuple[list[aggregates.Aggregate], list[str]]:
    aggs, tail = aggregates.parse(rest, t.now)
    by = fields(split_by(tail)[1]) if tail.strip() else []
    return [x for a in aggs for x in a.expand([c for c in t.columns if c not in by])], by


def stats(t: Table, rest: str) -> None:
    _, rest = options(rest, "allnum", "delim", "partitions", "dedup_splitvals")
    aggs, by = _parsed(rest, t)
    groups = aggregates.grouped(t.rows, by) if by else [((), t.rows)]
    t.rows = [{**dict(zip(by, key, strict=True)), **{a.column: a.compute(rows) for a in aggs}} for key, rows in groups]
    t.columns = list(dict.fromkeys([*by, *(a.column for a in aggs)]))


def eventstats(t: Table, rest: str) -> None:
    _, rest = options(rest, "allnum")
    aggs, by = _parsed(rest, t)
    done: list[tuple[Row, dict[str, Any]]] = []
    for _, rows in aggregates.grouped(t.rows, by) if by else [((), t.rows)]:
        found = {a.column: a.compute(rows) for a in aggs}
        done += [(r, found) for r in rows]
    for r, found in done:
        r.update(found)
    t.add(*(a.column for a in aggs))


def streamstats(t: Table, rest: str) -> None:
    opts, rest = options(rest, "window", "current", "global", "time_window")
    aggs, by = _parsed(rest, t)
    size, current = whole(opts.get("window", ""), 0), yes(opts.get("current"), True)
    period = cells.span(opts["time_window"]) if "time_window" in opts else None
    before: dict[tuple[str, ...], deque[Row]] = defaultdict(lambda: deque(maxlen=size or None))
    for r in t.rows:
        if any(r.get(c) in (None, "") for c in by):
            continue
        seen = before[tuple(cells.text(r.get(c)) for c in by)]
        rows = [*seen, r] if current else list(seen)
        if size and current:
            rows = rows[-size:]
        if period is not None:
            rows = [x for x in rows if abs((x.get("_time") or 0) - (r.get("_time") or 0)) <= period]
        found = {a.column: a.compute(rows) for a in aggs}
        seen.append(dict(r))
        r.update(found)
    t.add(*(a.column for a in aggs))


def _pivot(t: Table, aggs: list[aggregates.Aggregate], over: str, split: str | None, limit: int, other: bool,
           keys: list[Any] | None = None) -> None:
    """One row for each value of `over`, one column for each value of `split`."""
    rows = [r for r in t.rows if r.get(over) not in (None, "")]
    groups = {cells.text(k[0]): (k[0], of) for k, of in aggregates.grouped(rows, [over])}
    for k in keys or []:
        groups.setdefault(cells.text(k), (k, []))
    ordered = sorted(groups.values(), key=lambda g: cells.order(g[0]))
    if split is None:
        t.rows = [{over: k, **{a.column: a.compute(of) for a in aggs}} for k, of in ordered]
        t.columns = [over, *(a.column for a in aggs)]
        return
    counts = Counter(cells.text(v) for r in rows for v in cells.each(r.get(split)) if v != "")
    kept = [k for k, _ in counts.most_common(limit or None)]

    def series(r: Row) -> set[str]:
        found = [cells.text(v) for v in cells.each(r.get(split)) if v != ""]
        return {v if v in kept else OTHER for v in found} if found else {NULL}
    names = sorted(kept) + [x for x in (OTHER, NULL) if (other or x == NULL) and any(x in series(r) for r in rows)]
    out = []
    for k, of in ordered:
        row: Row = {over: k}
        for a in aggs:
            for n in names:
                row[n if len(aggs) == 1 else f"{a.column}: {n}"] = a.compute([r for r in of if n in series(r)])
        out.append(row)
    t.rows, t.columns = out, [over, *(c for c in (out[0] if out else {}) if c != over)]


def chart(t: Table, rest: str) -> None:
    opts, rest = options(rest, "limit", "useother", "usenull", "span", "bins")
    aggs, tail = aggregates.parse(rest, t.now)
    m = re.match(r"\s*over\s+(\S+)(?:\s+by\s+(\S+))?\s*$", tail, re.I)
    by = [g for g in m.groups() if g] if m else fields(split_by(tail)[1]) if tail.strip() else []
    if not 1 <= len(by) <= 2:
        raise SplError("chart needs `over <field> [by <field>]` or `by <field> [<field>]`")
    limit = int(re.sub(r"\D", "", opts.get("limit", "10")) or 10)
    _pivot(t, aggs, by[0].strip("\"'"), by[1].strip("\"'") if len(by) == 2 else None, limit, yes(opts.get("useother"), True))


def timechart(t: Table, rest: str) -> None:
    opts, rest = options(rest, "span", "limit", "useother", "usenull", "bins", "cont", "partial", "minspan", "fixedrange")
    aggs, tail = aggregates.parse(rest, t.now)
    by = fields(split_by(tail)[1]) if tail.strip() else []
    if len(by) > 1:
        raise SplError("timechart takes one field after `by`")
    times = [x for r in t.rows if (x := cells.number(r.get("_time"))) is not None]
    if not times:
        t.rows, t.columns = [], ["_time", *(a.column for a in aggs)]
        return
    length = max(times) - min(times)
    step = cells.span(opts["span"]) if "span" in opts else next(
        (s for s in (10, 60, 300, 1800, 3600, 86400) if length / s <= 100), 604800)
    for r in t.rows:
        at = cells.number(r.get("_time"))
        r["_time"] = None if at is None else int(at // step * step)
    first, last = int(min(times) // step * step), int(max(times) // step * step)
    if (last - first) / step > MOST_BUCKETS:
        raise SplError("timechart: too many intervals for the period, use a larger span")
    limit = int(re.sub(r"\D", "", opts.get("limit", "10")) or 10)
    keys = list(range(first, last + 1, step)) if yes(opts.get("cont"), True) else None
    _pivot(t, aggs, "_time", by[0] if by else None, limit, yes(opts.get("useother"), True), keys)


def _ranked(t: Table, rest: str, rarest: bool) -> None:
    opts, rest = options(rest, "limit", "showperc", "showcount", "countfield", "percentfield", "useother")
    n = re.match(r"\s*(\d+)\s+", rest)
    limit = int(n.group(1)) if n else whole(opts.get("limit", ""), 10)
    of, per = split_by(rest[n.end():] if n else rest)
    names, by = fields(of), fields(per) if per.strip() else []
    count, percent = opts.get("countfield", "count"), opts.get("percentfield", "percent")
    out = []
    for key, rows in aggregates.grouped(t.rows, by) if by else [((), t.rows)]:
        found = aggregates.grouped(rows, names)
        total = sum(len(g) for _, g in found)
        found.sort(key=lambda g: len(g[1]), reverse=not rarest)
        for values, g in found[: limit or None]:
            row = {**dict(zip(by, key, strict=True)), **dict(zip(names, values, strict=True))}
            out.append({**row, count: len(g), percent: round(100 * len(g) / total, 6)})
    hidden = {c for c, o in ((count, "showcount"), (percent, "showperc")) if not yes(opts.get(o), True)}
    t.rows, t.columns = out, [c for c in (*by, *names, count, percent) if c not in hidden]


def top(t: Table, rest: str) -> None:
    _ranked(t, rest, rarest=False)


def rare(t: Table, rest: str) -> None:
    _ranked(t, rest, rarest=True)


def transaction(t: Table, rest: str) -> None:
    opts, rest = options(rest, "maxspan", "maxpause", "maxevents", "keepevicted", "mvlist")
    if re.search(r"\b(starts|ends)with\b", rest, re.I):
        raise SplError("transaction: startswith and endswith are not supported by the simulator")
    by = fields(rest)
    most, pause = (cells.span(opts[k]) if opts.get(k, "-1") != "-1" else None for k in ("maxspan", "maxpause"))
    limit = whole(opts.get("maxevents", ""), 1000)
    out = []
    for _, rows in aggregates.grouped(t.rows, by):
        groups: list[list[Row]] = []
        for r in sorted(rows, key=lambda r: r.get("_time") or 0):
            at, last = r.get("_time") or 0, groups[-1] if groups else None
            if last is None or len(last) >= limit or (most is not None and at - (last[0].get("_time") or 0) > most) or (
                    pause is not None and at - (last[-1].get("_time") or 0) > pause):
                groups.append([r])
            else:
                last.append(r)
        for g in groups:
            row: Row = {}
            for c in dict.fromkeys(k for r in g for k in r):
                row[c] = cells.one_or_many(list(dict.fromkeys(v for r in g for v in cells.each(r.get(c)) if v != "")))
            start, end = g[0].get("_time") or 0, g[-1].get("_time") or 0
            out.append({**row, "_time": start, "duration": round(end - start, 3), "eventcount": len(g)})
    t.rows = sorted(out, key=lambda r: r["_time"], reverse=True)
    t.add("duration", "eventcount")


COMMANDS = {"stats": stats, "eventstats": eventstats, "streamstats": streamstats, "chart": chart, "timechart": timechart,
            "top": top, "rare": rare, "transaction": transaction}
