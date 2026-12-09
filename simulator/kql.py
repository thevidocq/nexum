"""A small subset of KQL, enough for the investigation agent's queries against the simulated workspace.

Supported:

    Table
    | where <condition>            ==  !=  =~  !~  has  !has  contains  !contains  startswith  in (...)  !in (...)
                                    >  >=  <  <=  (numbers, datetimes, ago(7d), now())   joined by and / or
    | project col, col
    | summarize count() by col, col          (also: summarize count())
    | distinct col, col
    | sort by col [asc|desc]  (also: order by)
    | take N  (also: limit N)

Anything else is refused with `KqlError`, which the emulator turns into the API's 400 `BadArgumentError`.
Not a validator of real KQL: a query that works here may need small changes on a real workspace.
"""

import re
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any

Row = dict[str, Any]


class KqlError(Exception):
    pass


_TOKEN = re.compile(r"""\s*(?:(?P<str>"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')|(?P<num>\d+(?:\.\d+)?[dhms]?)|"""
                    r"""(?P<op>==|!=|=~|!~|>=|<=|>|<|\(|\)|,)|(?P<word>!?[A-Za-z_][A-Za-z0-9_]*))""")
_UNITS = {"d": "days", "h": "hours", "m": "minutes", "s": "seconds"}


def _tokens(text: str) -> list[tuple[str, str]]:
    out, pos, text = [], 0, text.strip()
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            raise KqlError(f"unsupported syntax near: {text[pos:pos + 20]!r}")
        kind = m.lastgroup or ""
        value = m.group(kind)
        if kind == "str":
            value = value[1:-1].encode().decode("unicode_escape")
        out.append((kind, value))
        pos = m.end()
    return out


def _value(tok: tuple[str, str], toks: list[tuple[str, str]], now: datetime) -> Any:
    kind, v = tok
    if kind == "str":
        return v
    if kind == "num":
        if v[-1] in _UNITS:
            return timedelta(**{_UNITS[v[-1]]: float(v[:-1])})
        return float(v)
    if kind == "word" and v in ("ago", "now"):
        if not toks or toks.pop(0)[1] != "(":
            raise KqlError(f"{v} needs parentheses")
        if v == "now":
            toks.pop(0)
            return now
        span = _value(toks.pop(0), toks, now)
        toks.pop(0)  # )
        if not isinstance(span, timedelta):
            raise KqlError("ago() needs a timespan such as 7d or 12h")
        return now - span
    if kind == "word" and v in ("datetime",):
        toks.pop(0)
        raw = []
        while toks and toks[0][1] != ")":
            raw.append(toks.pop(0)[1])
        toks.pop(0)
        return datetime.fromisoformat("".join(raw).replace("Z", "+00:00"))
    if kind == "word" and v in ("true", "false"):
        return v == "true"
    raise KqlError(f"unsupported value {v!r}")


def _compare(left: Any, op: str, right: Any) -> bool:
    if left is None:
        return op in ("!=", "!~", "!has", "!contains", "!in")
    if op in ("==", "!="):
        eq = (str(left) == str(right)) if isinstance(right, str) else left == right
        return eq if op == "==" else not eq
    if op in ("=~", "!~"):
        eq = str(left).lower() == str(right).lower()
        return eq if op == "=~" else not eq
    if op in ("has", "contains", "!has", "!contains"):
        hit = str(right).lower() in str(left).lower()
        return hit if not op.startswith("!") else not hit
    if op == "startswith":
        return str(left).lower().startswith(str(right).lower())
    if op in ("in", "!in"):
        hit = str(left).lower() in {str(x).lower() for x in right}
        return hit if op == "in" else not hit
    if isinstance(left, str) and isinstance(right, datetime):
        left = datetime.fromisoformat(left.replace("Z", "+00:00"))
    try:
        return {">": left > right, ">=": left >= right, "<": left < right, "<=": left <= right}[op]
    except TypeError as exc:
        raise KqlError(f"cannot compare {left!r} {op} {right!r}") from exc


def _condition(toks: list[tuple[str, str]], now: datetime):
    """Parse `a op b (and|or a op b)*` into a predicate; `and` binds tighter than `or`."""
    def atom():
        if toks and toks[0][1] == "(":
            toks.pop(0)
            inner = expr()
            toks.pop(0)
            return inner
        col = toks.pop(0)
        if col[0] != "word":
            raise KqlError(f"expected a column, found {col[1]!r}")
        op = toks.pop(0)[1]
        if op in ("in", "!in"):
            toks.pop(0)  # (
            items = []
            while toks[0][1] != ")":
                tok = toks.pop(0)
                if tok[1] != ",":
                    items.append(_value(tok, toks, now))
            toks.pop(0)
            right: Any = items
        else:
            right = _value(toks.pop(0), toks, now)
        name = col[1]
        return lambda row: _compare(row.get(name), op, right)

    def conj():
        parts = [atom()]
        while toks and toks[0][1] == "and":
            toks.pop(0)
            parts.append(atom())
        return lambda row: all(p(row) for p in parts)

    def expr():
        parts = [conj()]
        while toks and toks[0][1] == "or":
            toks.pop(0)
            parts.append(conj())
        return lambda row: any(p(row) for p in parts)

    pred = expr()
    if toks:
        raise KqlError(f"unexpected {toks[0][1]!r} in the condition")
    return pred


def _columns(text: str) -> list[str]:
    cols = [c.strip() for c in text.split(",") if c.strip()]
    if not cols or not all(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", c) for c in cols):
        raise KqlError(f"unsupported column list: {text!r}")
    return cols


def run(query: str, tables: dict[str, list[Row]], now: datetime | None = None) -> tuple[list[str], list[Row]]:
    """Run the query on the tables; returns the column names and the rows."""
    now = now or datetime.now(UTC)
    stages = [s.strip() for s in re.split(r"\n?\s*\|", query.strip()) if s.strip()]
    if not stages:
        raise KqlError("empty query")
    source = stages[0]
    if source.startswith("."):
        raise KqlError("control commands are not queries")
    if source not in tables:
        raise KqlError(f"'{source}': table not found in the workspace")
    rows = list(tables[source])
    columns = list(rows[0]) if rows else []
    for stage in stages[1:]:
        word, _, rest = stage.partition(" ")
        rest = rest.strip()
        if word == "where":
            pred = _condition(_tokens(rest), now)
            rows = [r for r in rows if pred(r)]
        elif word in ("take", "limit"):
            rows = rows[: int(rest)]
        elif word == "project":
            columns = _columns(rest)
            rows = [{c: r.get(c) for c in columns} for r in rows]
        elif word == "distinct":
            columns = _columns(rest)
            seen, out = set(), []
            for r in rows:
                key = tuple(r.get(c) for c in columns)
                if key not in seen:
                    seen.add(key)
                    out.append(dict(zip(columns, key, strict=True)))
            rows = out
        elif word == "summarize":
            m = re.fullmatch(r"(?:(\w+)\s*=\s*)?count\(\)(?:\s+by\s+(.+))?", rest)
            if not m:
                raise KqlError("only summarize count() [by columns] is supported")
            name = m.group(1) or "count_"
            by = _columns(m.group(2)) if m.group(2) else []
            counts = Counter(tuple(r.get(c) for c in by) for r in rows)
            columns = [*by, name]
            rows = [{**dict(zip(by, key, strict=True)), name: n} for key, n in counts.items()]
        elif word in ("sort", "order"):
            m = re.fullmatch(r"by\s+(\w+)(?:\s+(asc|desc))?", rest)
            if not m:
                raise KqlError("only sort by <column> [asc|desc] is supported")
            col, desc = m.group(1), m.group(2) != "asc"
            rows.sort(key=lambda r: (r.get(col) is None, r.get(col)), reverse=desc)
        else:
            raise KqlError(f"operator '{word}' is not supported by the simulator")
    return columns, rows
