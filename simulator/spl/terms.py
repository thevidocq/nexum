"""The terms of a search: `index=x field=value field!=value field>5 field IN (a, b) "words" NOT (… OR …)`.

Terms side by side are all needed (AND); OR binds tighter than AND, as in the search command. Values may use `*` and are
compared without case. `field!=value` needs the field, `NOT field=value` does not."""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from simulator.spl import cells
from simulator.spl.errors import SplError

Row = dict[str, Any]
Test = Callable[[Row], bool]
_TOKEN = re.compile(
    r"""\s*(?:(?P<paren>[(),])|(?P<str>"(?:[^"\\]|\\.)*")|(?P<op>!=|<=|>=|==|=|<|>)|"""
    r"""(?P<word>(?:[^\s()",=!<>]|!(?!=))+))""", re.S)
_PERIOD = {"earliest", "latest", "_index_earliest", "_index_latest"}  # the connector sends the period apart


@dataclass
class Search:
    test: Test
    indexes: list[str] = field(default_factory=list)


def _unquote(raw: str) -> str:
    return re.sub(r'\\(["\\])', r"\1", raw[1:-1])


def _words(value: str) -> Test:
    pattern = f"*{value}*"
    return lambda r: any(cells.wildcard(x, pattern) for k, v in r.items() if k not in ("index", "_raw") for x in cells.each(v))


def _field(name: str, op: str, value: str) -> Test:
    if op in ("=", "==", "!="):
        def equal(r: Row) -> bool:
            # A field without a value is not in the event.
            found = [x for x in cells.each(r.get(name)) if x != "" or value == ""]
            hit = any(cells.wildcard(x, value) for x in found)
            return bool(found) and not hit if op == "!=" else hit
        return equal
    tests = {"<": lambda c: c < 0, "<=": lambda c: c <= 0, ">": lambda c: c > 0, ">=": lambda c: c >= 0}
    wanted = cells.to_seconds(value) if name == "_time" else value
    return lambda r: any((c := cells.compare(x, wanted)) is not None and tests[op](c) for x in cells.each(r.get(name)))


class _Parser:
    def __init__(self, text: str) -> None:
        self.toks: list[tuple[str, str]] = []
        self.i, self.indexes = 0, []
        pos, text = 0, text.rstrip()
        while pos < len(text):
            m = _TOKEN.match(text, pos)
            if not m:
                raise SplError(f"the search is malformed near '{text[pos:pos + 20].strip()}' (unbalanced quotes?)")
            self.toks.append((m.lastgroup or "", m.group(m.lastgroup or "")))
            pos = m.end()

    def _is(self, kind: str, *values: str) -> bool:
        return self.i < len(self.toks) and self.toks[self.i][0] == kind and (not values or self.toks[self.i][1] in values)

    def _take(self) -> tuple[str, str]:
        if self.i >= len(self.toks):
            raise SplError("the search ends too early")
        self.i += 1
        return self.toks[self.i - 1]

    def all_of(self) -> Test:
        parts = []
        while self.i < len(self.toks) and not self._is("paren", ")"):
            if self._is("word", "AND"):
                self.i += 1
                continue
            parts.append(self._any_of())
        return lambda r: all(p(r) for p in parts)

    def _any_of(self) -> Test:
        parts = [self._one()]
        while self._is("word", "OR"):
            self.i += 1
            parts.append(self._one())
        return parts[0] if len(parts) == 1 else lambda r: any(p(r) for p in parts)

    def _one(self) -> Test:
        kind, value = self._take()
        if (kind, value) == ("word", "NOT"):
            inner = self._one()
            return lambda r: not inner(r)
        if (kind, value) == ("paren", "("):
            inner = self.all_of()
            if self._take() != ("paren", ")"):
                raise SplError("unbalanced parentheses in the search")
            return inner
        if kind in ("paren", "op") or value == "OR":
            raise SplError(f"the search is malformed: unexpected '{value}'")
        name = _unquote(value) if kind == "str" else value
        if self._is("op"):
            return self._compared(name, self._take()[1])
        if kind == "word" and self.i < len(self.toks) and self.toks[self.i] in (("word", "IN"), ("word", "in")) \
                and self.toks[self.i + 1:self.i + 2] == [("paren", "(")]:
            self.i += 2
            return self._listed(name)
        return _words(name)

    def _value(self) -> str:
        kind, value = self._take()
        if kind not in ("str", "word"):
            raise SplError(f"the search is malformed: unexpected '{value}'")
        return _unquote(value) if kind == "str" else value

    def _compared(self, name: str, op: str) -> Test:
        value = self._value()
        # A value with an = inside, such as a command line without quotes, is one word.
        if name.lower() == "index" and op in ("=", "=="):
            self.indexes.append(value)
        if name.lower() in _PERIOD:
            return lambda _r: True
        return _field(name.lower() if name.lower() == "index" else name, op, value)

    def _listed(self, name: str) -> Test:
        tests = []
        while not self._is("paren", ")"):
            value = self._value()
            if name.lower() == "index":
                self.indexes.append(value)
            tests.append(_field(name, "=", value))
            if self._is("paren", ","):
                self.i += 1
        self.i += 1
        return lambda r: any(t(r) for t in tests)


def compile_search(text: str) -> Search:
    p = _Parser(text)
    test = p.all_of()
    if p.i < len(p.toks):
        raise SplError("unbalanced parentheses in the search")
    return Search(test, p.indexes)
