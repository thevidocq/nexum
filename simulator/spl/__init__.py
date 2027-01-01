"""SPL emulation for the connector's own searches and the investigation agent's queries against a simulated Splunk.

Sources (the first stage):

    search index=<name> [terms]      | inputlookup <lookup>      | tstats count where index=* by index

- `terms`: the terms of a search (`field=value`, `!=`, `<`, `>`, `IN`, `AND`/`OR`/`NOT`, parentheses, words, `*`);
- `expressions`, `functions`: the language of `eval` and `where`;
- `aggregates`: the functions of `stats` and of the commands that count;
- `event_commands`: search, where, eval, fieldformat, head, tail, reverse, table, fields, rename, dedup, sort, rex, regex,
  bin/bucket, fillnull, filldown, makemv, mvexpand, nomv, mvcombine, convert, fieldsummary, uniq;
- `statistics_commands`: stats, eventstats, streamstats, chart, timechart, top, rare, transaction;
- `cells`, `table`, `arguments`, `errors`: values and times, the results, the options of a command, the failure.

Any other command is refused with "command '<name>' is not supported by the simulator": every failure is an `SplError`, which
the emulator turns into the API's 400 with a message. Times are UTC. Not a validator of real SPL.
"""

import re
from datetime import datetime

from simulator.querytext import split_pipes
from simulator.spl import cells, event_commands, statistics_commands
from simulator.spl.errors import SplError
from simulator.spl.table import Row, Table, columns_of, events
from simulator.spl.terms import compile_search

__all__ = ["SplError", "run"]

COMMANDS = {**event_commands.COMMANDS, **statistics_commands.COMMANDS}
_STAGE = re.compile(r"([A-Za-z_]\w*)\s*(.*)", re.S)


def _searched(text: str, indexes: dict[str, list[Row]]) -> list[Row]:
    found = compile_search(re.sub(r"^search\s+", "", text, flags=re.I))
    if not found.indexes:
        raise SplError("name the index (index=…)")
    rows = []
    for name in dict.fromkeys(found.indexes):
        if name not in indexes:
            raise SplError(f"index '{name}' does not exist")
        rows += events(name, indexes[name])
    return [r for r in rows if found.test(r)]


def _generated(text: str, indexes: dict[str, list[Row]], lookups: dict[str, list[Row]]) -> list[Row]:
    """A search that starts with a command."""
    word, _, rest = text.partition(" ")
    if word == "inputlookup":
        if rest.strip() not in lookups:
            raise SplError(f"lookup '{rest.strip()}' not found")
        return [dict(r) for r in lookups[rest.strip()]]
    if word == "tstats":
        if not re.fullmatch(r"count\s+where\s+index=\*\s+by\s+index", rest.strip()):
            raise SplError("only `| tstats count where index=* by index` is supported")
        return [{"index": n, "count": len(r)} for n, r in sorted(indexes.items()) if r]
    raise SplError(f"a search cannot start with the command '{word}' in the simulator")


def run(text: str, indexes: dict[str, list[Row]], lookups: dict[str, list[Row]], now: datetime) -> tuple[list[str], list[Row]]:
    """The names of the fields and the rows. `indexes`: the events of the period only, which the caller applies."""
    stages = split_pipes(text.strip())
    if stages == [""]:
        raise SplError("empty search")
    if stages[0] == "":
        rows = _generated(stages[1], indexes, lookups)
        columns = list(dict.fromkeys(k for r in rows for k in r))
        stages = stages[2:]
    else:
        rows = _searched(stages[0], indexes)
        if len({r["index"] for r in rows}) > 1:  # newest first, as one index already is
            rows.sort(key=lambda r: r["_time"] or 0, reverse=True)
        columns = columns_of(rows)
        stages = stages[1:]
    t = Table(columns, rows, now.timestamp())
    for stage in stages:
        m = _STAGE.fullmatch(stage)
        command = COMMANDS.get(m.group(1).lower()) if m else None
        if command is None:
            raise SplError(f"command '{m.group(1) if m else stage[:20]}' is not supported by the simulator")
        command(t, m.group(2).strip())  # type: ignore[union-attr]
    return t.columns, [{c: cells.shown_time(v) if c == "_time" else v for c in t.columns if (v := r.get(c)) is not None}
                       for r in t.rows]
