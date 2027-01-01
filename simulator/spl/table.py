"""The results of a search at a point of it: the columns shown and the rows."""

import json
from dataclasses import dataclass
from typing import Any

from simulator.spl import cells

Row = dict[str, Any]
HIDDEN = ("index", "_raw")  # every event has them; shown when they are asked for


@dataclass
class Table:
    columns: list[str]
    rows: list[Row]
    now: float

    def add(self, *columns: str) -> None:
        self.columns += [c for c in columns if c not in self.columns]


def events(index: str, rows: list[Row]) -> list[Row]:
    out = []
    for r in rows:
        shown = {k: v for k, v in r.items() if k != "_time"}
        out.append({**r, "_time": cells.to_seconds(r.get("_time")), "index": index, "_raw": json.dumps(shown, default=str)})
    return out


def columns_of(rows: list[Row]) -> list[str]:
    return list(dict.fromkeys(k for r in rows for k in r if k not in HIDDEN))
