"""KQL comparison and string operators, as predicates on two evaluated values.

- `==` `!=` `<` `<=` `>` `>=`: typed comparison (`values.equals` / `values.compare`), case-sensitive on text;
- `=~` `!~`: case-insensitive text equality;
- `has` (whole term, case-insensitive), `contains`, `startswith`, `endswith`, `hasprefix`, `hassuffix`, each
  with its `_cs` (case-sensitive) and `!` (negated) form;
- lists: `in` / `!in` (case-sensitive), `in~` / `!in~` (case-insensitive), `has_any`, `has_all`;
- `between (a .. b)` / `!between` (inclusive; `b` may be a timespan added to `a`), `matches regex`.

A null left side is the empty string for the text operators; it fails every positive comparison, so its
negated form is true.
"""

import re
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from simulator.kql import values

Binary = Callable[[Any, Any], bool]
_WORD = r"[^\W_]"  # a term character: letters and digits


def _has(hay: str, needle: str, cs: bool) -> bool:
    if not needle:
        return True
    pattern = rf"(?<!{_WORD}){re.escape(needle)}(?!{_WORD})"
    return re.search(pattern, hay, 0 if cs else re.IGNORECASE) is not None


def _prefix_term(hay: str, needle: str, cs: bool) -> bool:
    return re.search(rf"(?<!{_WORD}){re.escape(needle)}", hay, 0 if cs else re.IGNORECASE) is not None


def _suffix_term(hay: str, needle: str, cs: bool) -> bool:
    return re.search(rf"{re.escape(needle)}(?!{_WORD})", hay, 0 if cs else re.IGNORECASE) is not None


def _fold(fn: Callable[[str, str], bool]) -> Callable[[str, str, bool], bool]:
    return lambda h, n, cs: fn(h, n) if cs else fn(h.lower(), n.lower())


_TEXT: dict[str, Callable[[str, str, bool], bool]] = {
    "has": _has,
    "contains": _fold(lambda h, n: n in h),
    "startswith": _fold(lambda h, n: h.startswith(n)),
    "endswith": _fold(lambda h, n: h.endswith(n)),
    "hasprefix": _prefix_term,
    "hassuffix": _suffix_term,
}


def _text_op(base: str, cs: bool) -> Binary:
    fn = _TEXT[base]
    return lambda left, right: fn(values.text(left), values.text(right), cs)


def _ordering(test: Callable[[int], bool]) -> Binary:
    def op(left: Any, right: Any) -> bool:
        c = values.compare(left, right)
        return c is not None and test(c)
    return op


def _iequal(left: Any, right: Any) -> bool:
    return values.text(left).lower() == values.text(right).lower()


BINARY: dict[str, Binary] = {
    "==": values.equals, "<": _ordering(lambda c: c < 0), "<=": _ordering(lambda c: c <= 0),
    ">": _ordering(lambda c: c > 0), ">=": _ordering(lambda c: c >= 0), "=~": _iequal,
}
BINARY.update({f"{base}{'_cs' if cs else ''}": _text_op(base, cs) for base in _TEXT for cs in (False, True)})


def _flat(items: list[Any]) -> list[Any]:
    out: list[Any] = []
    for x in items:
        out.extend(_flat(x) if isinstance(x, list) else [x])
    return out


LIST: dict[str, Callable[[Any, list[Any]], bool]] = {
    "in": lambda left, items: any(values.equals(left, x) for x in _flat(items)),
    "in~": lambda left, items: any(_iequal(left, x) for x in _flat(items)),
    "has_any": lambda left, items: any(_has(values.text(left), values.text(x), False) for x in _flat(items)),
    "has_all": lambda left, items: all(_has(values.text(left), values.text(x), False) for x in _flat(items)),
}


def negated(op: str) -> str | None:
    """`!has` → `has`, `!=` → `==`, `!~` → `=~`; None when the operator is not a negated form."""
    if op == "!=":
        return "=="
    if op == "!~":
        return "=~"
    return op[1:] if op.startswith("!") and len(op) > 2 else None


def between(value: Any, low: Any, high: Any) -> bool:
    if isinstance(high, timedelta) and isinstance(low, datetime | timedelta):
        high = low + high
    lo, hi = values.compare(value, low), values.compare(value, high)
    return lo is not None and hi is not None and lo >= 0 and hi <= 0


def matches(value: Any, pattern: Any) -> bool:
    return re.search(values.text(pattern), values.text(value)) is not None
