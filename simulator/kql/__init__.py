"""KQL emulation for the investigation agent's queries against a simulated Sentinel workspace.

A query is a table, then tabular operators after `|`; `//` comments are ignored and pipes inside strings are
text. The modules:

- `lexer`: tokens (strings, datetime literals and bare ISO datetimes, timespans, numbers, operators);
- `values`: typed comparison and arithmetic of cells (numbers against numeric strings, datetimes in UTC);
- `operators`: `==`, `=~`, `has`, `contains`, `startswith`, `endswith`, `in`, `in~`, `has_any`, `between`, ...;
- `functions`: scalar functions (`ago`, `now`, `bin`, `tostring`, `toint`, `isempty`, `not`, `iff`, ...);
- `parser`: scalar expressions (`and` binds tighter than `or`, parentheses, arithmetic, dotted names);
- `aggregates`: `summarize` aggregations (`count`, `dcount`, `make_set`, `arg_max`, ...);
- `tabular`: `where`, `project`, `project-away`, `project-rename`, `extend`, `summarize`, `top`, `count`,
  `distinct`, `sort`/`order`, `take`/`limit`.

Not supported, refused with "operator not supported by the simulator: <op>": `let`, `union`, `join`,
`search`, `lookup`, `mv-expand`, `parse`, `make-series`, `evaluate` and any other operator. Every failure,
including a name that is not a column ("Failed to resolve scalar expression named 'X'"), is a `KqlError`,
which the emulator answers with the API's 400 `BadArgumentError`. Not a validator of real KQL.
"""

import re
from datetime import UTC, datetime
from typing import Any

from simulator.kql.errors import KqlError, unsupported_operator
from simulator.kql.parser import Parser, Scope
from simulator.kql.tabular import OPERATORS, Table
from simulator.querytext import split_pipes, strip_line_comments

__all__ = ["KqlError", "predicate", "run"]

Row = dict[str, Any]
_SOURCE_OPERATORS = ("let", "union", "join", "search", "find", "print", "range", "datatable", "externaldata",
                     "evaluate", "materialize", "lookup")
_OPERATOR = re.compile(r"([A-Za-z][\w-]*)(.*)", re.DOTALL)


def _source(text: str, tables: dict[str, list[Row]], schemas: dict[str, list[str]]) -> Table:
    if text.startswith("."):
        raise KqlError("control commands are not queries")
    first = re.match(r"[A-Za-z_][\w-]*", text)
    if first and first.group(0) in _SOURCE_OPERATORS:
        raise unsupported_operator(first.group(0))
    if not first or first.group(0) != text:
        raise KqlError(f"a query starts with a table name: {text[:40]!r}")
    if text not in tables:
        raise KqlError(f"'{text}': table not found in the workspace")
    rows = [dict(r) for r in tables[text]]
    columns = list(schemas.get(text) or dict.fromkeys(k for r in rows for k in r))
    return Table(columns, rows)


def _run(query: str, tables: dict[str, list[Row]], now: datetime, schemas: dict[str, list[str]]) -> Table:
    stages = split_pipes(strip_line_comments(query).strip())
    if not stages or not stages[0]:
        raise KqlError("empty query" if len(stages) <= 1 else "a query starts with a table name")
    table = _source(stages[0], tables, schemas)
    for stage in stages[1:]:
        m = _OPERATOR.fullmatch(stage)
        if not m:
            raise KqlError(f"expected an operator after '|', found {stage[:40]!r}")
        name, rest = m.group(1), m.group(2).strip()
        if name not in OPERATORS:
            raise unsupported_operator(name)
        table = OPERATORS[name](table, rest, now)
    return table


def run(query: str, tables: dict[str, list[Row]], now: datetime | None = None,
        schemas: dict[str, list[str]] | None = None) -> tuple[list[str], list[Row]]:
    """Run the query on the tables; returns the column names and the rows. `schemas` gives the columns of each
    table (an empty table still has them); without it, the columns are the keys of the rows."""
    try:
        table = _run(query, tables, now or datetime.now(UTC), schemas or {})
    except KqlError:
        raise
    except Exception as exc:  # any other failure of the engine is a bad query, never a server error
        raise KqlError(f"the query cannot be evaluated: {exc}") from exc
    return table.columns, table.rows


def predicate(condition: str, now: datetime, columns: set[str] | None = None):
    """A `where` condition as a function of a row (True when it matches); `columns=None` takes any name as a
    column, as SPL's `where` does on missing fields."""
    try:
        p = Parser(condition, Scope(columns, now))
        fn = p.expr().fn
        p.end()
    except KqlError:
        raise
    except Exception as exc:
        raise KqlError(f"the condition cannot be parsed: {exc}") from exc

    def test(row: Row) -> bool:
        try:
            return fn(row) is True
        except KqlError:
            raise
        except Exception as exc:
            raise KqlError(f"the condition cannot be evaluated: {exc}") from exc
    return test
