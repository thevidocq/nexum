"""The order of the alarm queue and of the case list: by any column, in either direction (`title`, `-title`).

Both lists take the same `sort` and the same rules: a row with nothing in the column is last in both directions, and rows
that tie are the newest first. A column is one or more keys; with them comes the keyset cursor (alarms)."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, String, and_, case, cast, func, or_, select, tuple_

from app.ai import standing
from app.core.errors import Invalid
from app.domain.alarm_states import STATES
from app.models import AiRun

DEFAULT = "-severity"
# The two orders of the menu the columns replaced: still in saved queues and in pages open during an upgrade.
FORMER = {"priority": DEFAULT, "newest": "age"}
SHARED = ("severity", "id", "title", "verdict", "state", "owner", "age")
ALARM_COLUMNS = (*SHARED, "case")
CASE_COLUMNS = (*SHARED, "composition")
TEXT = 120  # characters compared, so a cursor stays short


@dataclass(frozen=True)
class Key:
    """One expression of the order, never null; `kind` reads its value back from a cursor."""
    expression: Any
    desc: bool
    kind: type = str


def parse(sort: str, columns: tuple[str, ...]) -> tuple[str, bool]:
    """The column and whether it is descending."""
    sort = FORMER.get(sort, sort)
    column = sort.removeprefix("-")
    if column not in columns:
        raise Invalid("invalid_sort", "Unknown sort column.", field="sort")
    return column, sort.startswith("-")


def allowed(sort: str, *, ai: bool) -> str:
    """The order by verdict is for who sees the verdicts; the default one otherwise."""
    return DEFAULT if sort.removeprefix("-") == "verdict" and not ai else sort


def text(expression) -> Any:
    return func.left(func.lower(expression), TEXT)


def values(expression, desc: bool, kind: type = str) -> list[Key]:
    """A column that may be empty: the empty ones last, whatever the direction."""
    empty: Any = "" if kind is str else 0
    return [Key(case((expression.is_(None), 1), else_=0), False, int), Key(func.coalesce(expression, empty), desc, kind)]


def reference(expression, desc: bool) -> list[Key]:
    """A reference in its natural order (#999 before #1000): what precedes its final number, then the number."""
    number = cast(func.substring(expression, r"(\d{1,18})\D*$"), BigInteger)
    prefix = func.lower(func.regexp_replace(expression, r"\d{1,18}\D*$", ""))
    return [*values(prefix, desc), Key(func.coalesce(number, 0), desc, int)]


def state(alarm, desc: bool) -> list[Key]:
    """In the order the work goes: new first, closed last."""
    return values(case({s: n for n, s in enumerate(STATES)}, value=alarm.state), desc, int)


def verdict(alarm, desc: bool) -> list[Key]:
    """As the *AI verdict* column reads: what waits for a decision first, then the running, the decided and the failed
    ones; the same ones by outcome."""
    def latest(column):
        return (select(column).where(AiRun.alarm_id == alarm.id, AiRun.kind == "investigation", standing.counts())
                .order_by(AiRun.created_at.desc()).limit(1).correlate(alarm).scalar_subquery())

    stage = case((AiRun.status.in_(("queued", "running")), 2), (AiRun.status == "failed", 5),
                 (AiRun.review_state == "awaiting", 0), (AiRun.review_state == "needs_analyst", 1),
                 (AiRun.review_state == "rejected", 4), else_=3)
    outcome = case((AiRun.status == "succeeded", AiRun.result["verdict"]["outcome"].astext))
    return [*values(latest(stage), desc, int), Key(func.coalesce(latest(outcome), cast("", String)), desc)]


def ordering(keys: list[Key]) -> list:
    return [k.expression.desc() if k.desc else k.expression.asc() for k in keys]


def after(keys: list[Key], cursor: Any) -> Any:
    """The rows that follow the cursor's in this order."""
    if not isinstance(cursor, list) or len(cursor) != len(keys):
        raise Invalid("invalid_cursor", "The page cursor is not valid.")
    try:
        at = [_read(k.kind, v) for k, v in zip(keys, cursor, strict=True)]
    except (TypeError, ValueError) as exc:
        raise Invalid("invalid_cursor", "The page cursor is not valid.") from exc
    if all(k.desc for k in keys):  # one comparison of rows: the queue's index serves it
        return tuple_(*(k.expression for k in keys)) < tuple_(*at)
    return or_(*(and_(*(keys[j].expression == at[j] for j in range(i)),
                      k.expression < at[i] if k.desc else k.expression > at[i]) for i, k in enumerate(keys)))


def _read(kind: type, value: Any) -> Any:
    if type(value) is not (kind if kind is int else str):  # not isinstance: true is an int
        raise ValueError(value)
    return datetime.fromisoformat(value) if kind is datetime else uuid.UUID(value) if kind is uuid.UUID else value


def written(value: Any) -> Any:
    """A key's value in a cursor."""
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value) if isinstance(value, uuid.UUID) else value
