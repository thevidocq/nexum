"""What a search language reads, when a query names it in a condition (an index in SPL, an event type in UDM) instead of
starting with a table: the names every result is bound to. `a OR b` is bound only when both are; `NOT a` binds nothing.
"""

from collections.abc import Callable

ANY = "*"  # a query not bound to named tables: it may read any (never within a list of allowed tables)
_WORDS = ("AND", "OR", "NOT")


def bound(items: list[str], names: Callable[[str], set[str]], *, or_first: bool) -> set[str] | None:
    """The names the condition is bound to, or None when it can match without one. `items`: parentheses, AND, OR, NOT
    and terms (two terms in a row are an AND); `names`: those a term binds to, if any. `or_first`: OR binds tighter than
    AND, as in SPL. A condition that is not well formed is bound to nothing."""
    pos = 0

    def peek() -> str | None:
        return items[pos] if pos < len(items) else None

    def unary() -> set[str] | None:
        nonlocal pos
        item = peek()
        if item is None or item in (")", "AND", "OR"):
            raise ValueError("not a condition")
        pos += 1
        if item == "NOT":
            unary()
            return None
        if item == "(":
            inner = expression()
            if peek() != ")":
                raise ValueError("unbalanced")
            pos += 1
            return inner
        return names(item) or None

    def any_of(part: Callable[[], set[str] | None]) -> set[str] | None:
        nonlocal pos
        found = [part()]
        while peek() == "OR":
            pos += 1
            found.append(part())
        return None if any(f is None for f in found) else set().union(*found)

    def all_of(part: Callable[[], set[str] | None]) -> set[str] | None:
        nonlocal pos
        found = [part()]
        while (item := peek()) is not None and item not in (")", "OR"):
            if item == "AND":
                pos += 1
            found.append(part())
        kept = [f for f in found if f]
        return set().union(*kept) if kept else None

    def expression() -> set[str] | None:
        return all_of(lambda: any_of(unary)) if or_first else any_of(lambda: all_of(unary))

    try:
        out = expression()
    except (ValueError, RecursionError):
        return None
    return out if pos == len(items) else None


def word(item: str) -> str:
    """An operator in capitals, anything else as written."""
    return item.upper() if item.upper() in _WORDS else item


__all__ = ["ANY", "bound", "word"]
