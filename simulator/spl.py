"""A small subset of SPL, enough for the Splunk connector and the investigation agent's queries against a simulated
Splunk deployment.

Sources (the first stage):

    search index=<name> [field=value | field!=value | NOT field=value | "text"] ...   (values may use *)
    | inputlookup <lookup>
    | tstats count where index=* by index

Commands after `|`:

    search <terms as above>        where <condition>  (= == != > >= < <=, AND / OR, quoted strings, numbers)
    stats count [as name] [by f, f]    table f, f  /  fields f f    head N    sort [0] [-]f[, [-]f]
    dedup f[, f]                    fieldsummary   (the fields of the rows, one per row: `field`, `count`)

Anything else is refused with `SplError`, which the emulator turns into the API's 400 with a message. Not a
validator of real SPL: a query that works here may need small changes on a real deployment.
"""

import fnmatch
import re
import shlex
from collections import Counter
from datetime import datetime
from typing import Any

from simulator import kql

Row = dict[str, Any]


class SplError(Exception):
    pass


def _stages(text: str) -> list[str]:
    """Split at the pipes outside quotes."""
    out, cur, quote = [], [], ""
    for ch in text:
        if quote:
            cur.append(ch)
            if ch == quote:
                quote = ""
        elif ch in "\"'":
            quote = ch
            cur.append(ch)
        elif ch == "|":
            out.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur).strip())
    return [s for s in out]


def _match(value: Any, pattern: str) -> bool:
    if value is None:
        return False
    text = value.isoformat() if isinstance(value, datetime) else str(value)
    # Only * is a wildcard in SPL: brackets and ? are literal (a [nexum:<id>] marker is no character class).
    literal = re.sub(r"([\[\]?])", r"[\1]", pattern.lower())
    return fnmatch.fnmatchcase(text.lower(), literal)


def _terms(text: str) -> tuple[list[str], list[tuple[str, str, str]]]:
    """`index=x field=value NOT f=v "word"` → (indexes, [(field, op, value)]); a bare word is a search on _raw."""
    try:
        parts = shlex.split(text, posix=True)
    except ValueError as exc:
        raise SplError(f"unbalanced quotes: {exc}") from exc
    indexes, terms, negate = [], [], False
    for p in parts:
        if p.upper() == "NOT":
            negate = True
            continue
        if p.upper() == "AND":
            continue
        if p.upper() == "OR":
            raise SplError("OR in a search is not supported by the simulator: use where … OR …")
        m = re.fullmatch(r"([\w.:-]+)\s*(!=|=)\s*(.*)", p)
        if m:
            field, op, value = m.groups()
            if negate:
                op = "=" if op == "!=" else "!="
            if field.lower() == "index" and op == "=":
                indexes.append(value)
            elif field.lower() in ("earliest", "latest"):
                continue
            else:
                terms.append((field, op, value))
        else:
            terms.append(("_raw", "!=" if negate else "=", f"*{p}*"))
        negate = False
    return indexes, terms


def _filter(rows: list[Row], terms: list[tuple[str, str, str]]) -> list[Row]:
    def keep(r: Row) -> bool:
        for field, op, value in terms:
            if field == "_raw":
                hit = any(_match(v, value) for v in r.values())
            else:
                hit = _match(r.get(field), value)
            if hit != (op == "="):
                return False
        return True
    return [r for r in rows if keep(r)]


def _where(rows: list[Row], text: str, now: datetime) -> list[Row]:
    cond = re.sub(r"\bAND\b", "and", re.sub(r"\bOR\b", "or", text))
    cond = re.sub(r"(?<![=!<>])=(?!=)", "==", cond)
    try:
        pred = kql._condition(kql._tokens(cond), now)  # noqa: SLF001 - the same condition subset
    except kql.KqlError as exc:
        raise SplError(str(exc)) from exc
    return [r for r in rows if pred(r)]


def _fields(text: str) -> list[str]:
    cols = [c for c in re.split(r"[\s,]+", text.strip()) if c]
    if not cols or not all(re.fullmatch(r"[\w.:-]+", c) for c in cols):
        raise SplError(f"unsupported field list: {text!r}")
    return cols


def run(text: str, indexes: dict[str, list[Row]], lookups: dict[str, list[Row]],
        now: datetime) -> tuple[list[str], list[Row]]:
    """Run the search; returns the field names and the rows (the rows of the time range only, already applied to
    `indexes` by the caller)."""
    stages = _stages(text.strip())
    if stages and stages[0] == "":
        stages = stages[1:]  # a search that starts with a command
        first = stages.pop(0) if stages else ""
        word, _, rest = first.partition(" ")
        if word == "inputlookup":
            name = rest.strip()
            if name not in lookups:
                raise SplError(f"lookup '{name}' not found")
            rows = [dict(r) for r in lookups[name]]
        elif word == "tstats":
            if not re.fullmatch(r"count\s+where\s+index=\*\s+by\s+index", rest.strip()):
                raise SplError("only `| tstats count where index=* by index` is supported")
            rows = [{"index": n, "count": len(r)} for n, r in sorted(indexes.items()) if r]
        else:
            raise SplError(f"a search cannot start with the command '{word}' in the simulator")
    else:
        if not stages:
            raise SplError("empty search")
        first = re.sub(r"^search\s+", "", stages.pop(0), flags=re.I)
        names, terms = _terms(first)
        if not names:
            raise SplError("name the index (index=…)")
        rows = []
        for n in names:
            if n not in indexes:
                raise SplError(f"index '{n}' does not exist")
            rows += indexes[n]
        rows = _filter([dict(r) for r in rows], terms)
    columns = list(dict.fromkeys(k for r in rows[:50] for k in r))
    for stage in stages:
        word, _, rest = stage.partition(" ")
        rest = rest.strip()
        if word == "search":
            names, terms = _terms(rest)
            if names:
                raise SplError("index= only in the first search")
            rows = _filter(rows, terms)
        elif word == "where":
            rows = _where(rows, rest, now)
        elif word == "head":
            rows = rows[: int(rest or 10)]
        elif word in ("table", "fields"):
            columns = [c for c in _fields(rest.lstrip("+ "))]
            rows = [{c: r.get(c) for c in columns} for r in rows]
        elif word == "dedup":
            by = _fields(rest)
            seen, out = set(), []
            for r in rows:
                key = tuple(r.get(c) for c in by)
                if key not in seen:
                    seen.add(key)
                    out.append(r)
            rows = out
        elif word == "stats":
            m = re.fullmatch(r"count(?:\s+as\s+(\w+))?(?:\s+by\s+(.+))?", rest, re.I)
            if not m:
                raise SplError("only stats count [as name] [by fields] is supported")
            name = m.group(1) or "count"
            by = _fields(m.group(2)) if m.group(2) else []
            counts = Counter(tuple(r.get(c) for c in by) for r in rows)
            columns = [*by, name]
            rows = [{**dict(zip(by, key, strict=True)), name: n} for key, n in counts.items()]
        elif word == "sort":
            keys = [k.strip() for k in re.sub(r"^\d+\s+", "", rest).split(",") if k.strip()]
            for k in reversed(keys):
                desc = k.startswith("-")
                col = k.lstrip("+-")
                rows.sort(key=lambda r, c=col: (r.get(c) is None, str(r.get(c)) if not isinstance(
                    r.get(c), int | float) else r.get(c)), reverse=desc)
        elif word == "fieldsummary":
            counts = Counter(k for r in rows for k, v in r.items() if v not in (None, ""))
            columns = ["field", "count"]
            rows = [{"field": k, "count": n} for k, n in sorted(counts.items())]
        else:
            raise SplError(f"command '{word}' is not supported by the simulator")
    return columns, rows
