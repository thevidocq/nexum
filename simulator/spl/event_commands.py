"""The commands that filter, change and order the events: search, where, eval, rex, bin, table, sort, dedup, ..."""

import re
from collections import Counter
from typing import Any

from simulator.spl import cells
from simulator.spl.arguments import fields, options, whole, yes
from simulator.spl.errors import SplError
from simulator.spl.expressions import assignments, condition, unquote
from simulator.spl.functions import regex
from simulator.spl.table import HIDDEN, Table, columns_of
from simulator.spl.terms import compile_search


def search(t: Table, rest: str) -> None:
    found = compile_search(rest)
    t.rows = [r for r in t.rows if found.test(r)]


def where(t: Table, rest: str) -> None:
    test = condition(rest, t.now)
    t.rows = [r for r in t.rows if test(r)]


def eval_(t: Table, rest: str) -> None:
    for name, value in assignments(rest, t.now):
        for r in t.rows:
            r[name] = value(r)
        t.add(name)


def head(t: Table, rest: str) -> None:
    opts, rest = options(rest, "limit")
    t.rows = t.rows[: whole(opts.get("limit", rest), 10)]


def tail(t: Table, rest: str) -> None:
    n = whole(rest, 10)
    t.rows = t.rows[::-1][:n]


def reverse(t: Table, _rest: str) -> None:
    t.rows = t.rows[::-1]


def _expanded(names: list[str], t: Table) -> list[str]:
    out = []
    for n in names:
        out += [c for c in t.columns if cells.wildcard(c, n)] if "*" in n else [n]
    return list(dict.fromkeys(out))


def table(t: Table, rest: str) -> None:
    t.columns = _expanded(fields(rest), t)
    t.rows = [{c: r.get(c) for c in t.columns} for r in t.rows]


def fields_(t: Table, rest: str) -> None:
    m = re.match(r"\s*([+-])\s*", rest)
    names = _expanded(fields(rest[m.end():] if m else rest), t)
    if m and m.group(1) == "-":
        t.columns = [c for c in t.columns if c not in names]
        for r in t.rows:
            for c in names:
                r.pop(c, None)
        return
    # As in Splunk, the time stays with the events unless it is taken away.
    kept = [*(["_time"] if "_time" in t.columns and "_time" not in names else []), *names]
    t.columns = kept
    t.rows = [{c: r.get(c) for c in (*kept, *HIDDEN) if c in r or c in names} for r in t.rows]


def rename(t: Table, rest: str) -> None:
    pairs = re.findall(r"""("[^"]+"|'[^']+'|[\w.:*{}@-]+|[\w]+\([^)]*\))\s+as\s+("[^"]+"|'[^']+'|[\w.:*{}@-]+)""", rest, re.I)
    if not pairs:
        raise SplError("rename needs <field> AS <field>")
    for old, new in ((a.strip("\"'"), b.strip("\"'")) for a, b in pairs):
        names = {old: new}
        if "*" in old:
            head_, _, tail_ = old.partition("*")
            names = {c: new.replace("*", c[len(head_):len(c) - len(tail_)]) for c in t.columns if cells.wildcard(c, old)}
        t.columns = list(dict.fromkeys(names.get(c, c) for c in t.columns))
        t.rows = [{names.get(k, k): v for k, v in r.items()} for r in t.rows]


def dedup(t: Table, rest: str) -> None:
    opts, rest = options(rest, "keepevents", "keepempty", "consecutive")
    rest, _, order = re.sub(r"\bsortby\b", "sortby", rest, flags=re.I).partition("sortby")
    if order:
        sort(t, f"0 {order}")
    n = re.match(r"\s*(\d+)\s+", rest)
    most, by = int(n.group(1)) if n else 1, fields(rest[n.end():] if n else rest)
    seen: Counter[tuple[str, ...]] = Counter()
    out = []
    for r in t.rows:
        if any(r.get(c) is None for c in by):
            if yes(opts.get("keepempty")):
                out.append(r)
            continue
        key = tuple(cells.text(r.get(c)) for c in by)
        seen[key] += 1
        if seen[key] <= most:
            out.append(r)
    t.rows = out


def sort(t: Table, rest: str) -> None:
    opts, rest = options(rest, "limit")
    n = re.match(r"\s*(\d+)\b(?!\()\s*", rest)
    limit = int(n.group(1)) if n else whole(opts.get("limit", ""), 10_000)
    rest = rest[n.end():] if n else rest
    flip = re.search(r"\s(d|desc)\s*$", rest, re.I) is not None  # `sort <fields> desc` turns every key round
    rest = re.sub(r"\s(a|asc|d|desc)\s*$", "", rest, flags=re.I)
    keys = re.findall(r"""([+-]?)\s*(?:(?:auto|str|ip|num)\(([^)]+)\)|"([^"]+)"|'([^']+)'|([\w.:{}@]+))""", rest)
    if not keys:
        raise SplError("sort needs a field")
    for sign, *names in reversed(keys):
        col = next(x for x in names if x).strip()
        present = [r for r in t.rows if r.get(col) is not None]
        present.sort(key=lambda r, c=col: cells.order(r.get(c)), reverse=(sign == "-") != flip)
        t.rows = present + [r for r in t.rows if r.get(col) is None]
    t.rows = t.rows[: limit or None]


def rex(t: Table, rest: str) -> None:
    opts, rest = options(rest, "field", "max_match", "mode", "offset_field")
    quoted = re.search(r'"((?:[^"\\]|\\.)*)"', rest, re.S)
    if not quoted:
        raise SplError("rex needs a regex in double quotes")
    source, pattern = opts.get("field", "_raw"), unquote(quoted.group(0))
    if opts.get("mode") == "sed":
        m = re.fullmatch(r"s/((?:[^/\\]|\\.)*)/((?:[^/\\]|\\.)*)/(g?)", pattern)
        if not m:
            raise SplError("rex mode=sed: only s/regex/text/[g] is supported by the simulator")
        rx, by = regex(m.group(1)), re.sub(r"\\(\d)", r"\\g<\1>", m.group(2))
        for r in t.rows:
            if r.get(source) is not None:
                r[source] = rx.sub(by, cells.text(r[source]), count=0 if m.group(3) else 1)
        return
    rx = regex(pattern)
    if not rx.groupindex:
        raise SplError("rex needs a named group: (?<name>…)")
    most = whole(opts.get("max_match", ""), 1)
    for r in t.rows:
        found = [m for v in cells.each(r.get(source)) for m in rx.finditer(cells.text(v))][: most or None]
        for name in rx.groupindex:
            values = [m.group(name) for m in found if m.group(name) is not None]
            if values:
                r[name] = cells.one_or_many(values)
    t.add(*rx.groupindex)


def regex_(t: Table, rest: str) -> None:
    m = re.fullmatch(r"""\s*(?:([\w.:{}@]+)\s*(!=|=)\s*)?("(?:[^"\\]|\\.)*")\s*""", rest, re.S)
    if not m:
        raise SplError('regex needs <field>="<regex>"')
    rx, name, wanted = regex(unquote(m.group(3))), m.group(1) or "_raw", m.group(2) != "!="
    t.rows = [r for r in t.rows if any(rx.search(cells.text(v)) for v in cells.each(r.get(name))) is wanted]


def bin_(t: Table, rest: str) -> None:
    opts, rest = options(rest, "span", "bins", "minspan", "aligntime")
    m = re.fullmatch(r"([\w.:{}@]+)(?:\s+as\s+([\w.:{}@]+))?", rest, re.I)
    if not m:
        raise SplError("bin needs one field")
    source, name = m.group(1), m.group(2) or m.group(1)
    if source == "_time":
        size: Any = cells.span(opts.get("span", "1h"))
    elif (size := cells.number(opts.get("span", ""))) is None:
        raise SplError("bin needs span=<number> for a field that is not a time")
    for r in t.rows:
        v = cells.number(r.get(source))
        if v is not None:
            low = v // size * size
            r[name] = low if source == "_time" else f"{cells.text(low)}-{cells.text(low + size)}"
    t.add(name)


def fillnull(t: Table, rest: str) -> None:
    opts, rest = options(rest, "value")
    names = fields(rest) if rest else t.columns
    for r in t.rows:
        for c in names:
            if r.get(c) is None:
                r[c] = opts.get("value", "0")
    t.add(*names)


def filldown(t: Table, rest: str) -> None:
    last: dict[str, Any] = {}
    for r in t.rows:
        for c in _expanded(fields(rest), t) if rest else t.columns:
            if r.get(c) is None:
                r[c] = last.get(c)
            last[c] = r.get(c)


def makemv(t: Table, rest: str) -> None:
    opts, rest = options(rest, "delim", "tokenizer", "allowempty")
    for r in t.rows:
        for c in fields(rest):
            if r.get(c) is not None:
                parts = (re.findall(regex(opts["tokenizer"]), cells.text(r[c])) if "tokenizer" in opts
                         else cells.text(r[c]).split(opts.get("delim", " ")))
                r[c] = cells.one_or_many([p for p in parts if p])


def mvexpand(t: Table, rest: str) -> None:
    opts, rest = options(rest, "limit")
    name, most = fields(rest)[0], whole(opts.get("limit", ""), 0)
    t.rows = [{**r, name: v} for r in t.rows for v in (cells.each(r.get(name))[: most or None] or [None])]


def nomv(t: Table, rest: str) -> None:
    for r in t.rows:
        for c in fields(rest):
            if isinstance(r.get(c), list):
                r[c] = cells.text(r[c])


def mvcombine(t: Table, rest: str) -> None:
    _, rest = options(rest, "delim")
    name = fields(rest)[0]
    out: dict[tuple[str, ...], dict[str, Any]] = {}
    for r in t.rows:
        key = tuple(cells.text(r.get(c)) for c in t.columns if c != name)
        if key in out:
            out[key][name] = cells.each(out[key].get(name)) + cells.each(r.get(name))
        else:
            out[key] = dict(r)
    t.rows = list(out.values())


def convert(t: Table, rest: str) -> None:
    opts, rest = options(rest, "timeformat")
    calls = re.findall(r"(\w+)\(([^)]+)\)(?:\s+as\s+([\w.:{}@]+))?", rest, re.I)
    if not calls:
        raise SplError("convert needs a function, such as ctime(field)")
    for how, source, name in calls:
        if how.lower() not in ("ctime", "mktime", "num", "auto", "none"):
            raise SplError(f"convert: '{how}' is not supported by the simulator")
        for source_ in _expanded([source.strip()], t) if "*" in source else [source.strip()]:
            for r in t.rows:
                v = r.get(source_)
                if how.lower() == "ctime":
                    v = cells.strftime(v, opts.get("timeformat", "%m/%d/%Y %H:%M:%S"))
                elif how.lower() == "mktime":
                    v = cells.strptime(v, opts.get("timeformat", "%m/%d/%Y %H:%M:%S"))
                elif how.lower() in ("num", "auto"):
                    n = cells.number(v)
                    v = n if n is not None else v if how.lower() == "auto" else None
                r[name or source_] = v
            t.add(name or source_)


def fieldsummary(t: Table, _rest: str) -> None:
    names = [c for c in columns_of(t.rows)]
    found = {c: [v for r in t.rows for v in cells.each(r.get(c)) if v != ""] for c in names}
    t.columns = ["field", "count", "distinct_count"]
    t.rows = [{"field": c, "count": len(vs), "distinct_count": len({cells.text(v) for v in vs})}
              for c, vs in sorted(found.items()) if vs]


def uniq(t: Table, _rest: str) -> None:
    t.rows = [r for i, r in enumerate(t.rows) if i == 0 or r != t.rows[i - 1]]


COMMANDS = {"search": search, "where": where, "eval": eval_, "fieldformat": eval_, "head": head, "tail": tail, "reverse": reverse,
            "table": table, "fields": fields_, "rename": rename, "dedup": dedup, "sort": sort, "rex": rex, "regex": regex_,
            "bin": bin_, "bucket": bin_, "fillnull": fillnull, "filldown": filldown, "makemv": makemv, "mvexpand": mvexpand,
            "nomv": nomv, "mvcombine": mvcombine, "convert": convert, "fieldsummary": fieldsummary, "uniq": uniq}
