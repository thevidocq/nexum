"""The expressions of `eval`, `where` and `stats count(eval(...))`: parsed once, evaluated on each event.

Loosest first: OR, XOR, AND, NOT, comparison (`=` `==` `!=` `<` `<=` `>` `>=` `LIKE` `IN (…)`), `+ -` and `.` (joins
text), `* / %`. Text is in double quotes, a field name with odd characters in single quotes. A comparison with a field
that is not in the event is neither true nor false, and the event is left out."""

import re
from collections.abc import Callable
from typing import Any

from simulator.spl import cells, terms
from simulator.spl.errors import SplError
from simulator.spl.functions import FUNCTIONS

Row = dict[str, Any]
Eval = Callable[[Row], Any]
_TOKEN = re.compile(r"""\s*(?:(?P<str>"(?:[^"\\]|\\.)*")|(?P<field>'[^']*')|(?P<num>\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)|"""
                    r"""(?P<op>==|!=|<=|>=|<>|[-=<>+*/%.(),])|(?P<word>[A-Za-z_][\w:{}@]*))""", re.S)
_COMPARE: dict[str, Callable[[int], bool]] = {
    "=": lambda c: c == 0, "==": lambda c: c == 0, "!=": lambda c: c != 0, "<>": lambda c: c != 0,
    "<": lambda c: c < 0, "<=": lambda c: c <= 0, ">": lambda c: c > 0, ">=": lambda c: c >= 0}
_WORDS = {"AND", "OR", "XOR", "NOT", "LIKE", "IN"}


def unquote(raw: str) -> str:
    """A quoted string: only the quote and the backslash are escaped, so that a regex stays as it is written."""
    return re.sub(r'\\(["\\])', r"\1", raw[1:-1])


def tokenize(text: str) -> list[tuple[str, str]]:
    out, pos, text = [], 0, text.rstrip()
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m:
            raise SplError(f"the expression is malformed near '{text[pos:pos + 20].strip()}'")
        out.append((m.lastgroup or "", m.group(m.lastgroup or "")))
        pos = m.end()
    return out


def _truth(v: Any) -> bool | None:
    return v if isinstance(v, bool) or v is None else bool(cells.number(v))


def _not(v: Any) -> bool | None:
    b = _truth(v)
    return None if b is None else not b


def _arithmetic(op: str, a: Any, b: Any) -> Any:
    if a is None or b is None:
        return None
    x, y = cells.number(a), cells.number(b)
    if op == "." or (op == "+" and (x is None or y is None)):
        return cells.text(a) + cells.text(b)
    if x is None or y is None:
        return None
    if op in "/%" and y == 0:
        return None
    return {"+": lambda: x + y, "-": lambda: x - y, "*": lambda: x * y, "/": lambda: x / y, "%": lambda: x % y}[op]()


class Parser:
    def __init__(self, text: str, now: float) -> None:
        self.toks, self.i, self.now = tokenize(text), 0, now

    def at(self, *values: str) -> bool:
        if self.i >= len(self.toks):
            return False
        kind, value = self.toks[self.i]
        return (kind == "op" and value in values) or (kind == "word" and value.upper() in _WORDS and value.upper() in values)

    def accept(self, *values: str) -> str | None:
        if not self.at(*values):
            return None
        self.i += 1
        return self.toks[self.i - 1][1].upper()

    def expect(self, value: str) -> None:
        if not self.accept(value):
            raise SplError(f"the expression is malformed: expected '{value}'")

    def whole(self) -> Eval:
        out = self.expr()
        if self.i < len(self.toks):
            raise SplError(f"the expression is malformed: unexpected '{self.toks[self.i][1]}'")
        return out

    def expr(self) -> Eval:
        left = self._xor()
        while self.accept("OR"):
            left = self._either(left, self._xor())
        return left

    @staticmethod
    def _either(a: Eval, b: Eval) -> Eval:
        return lambda r: True if _truth(a(r)) or _truth(b(r)) else False

    def _xor(self) -> Eval:
        left = self._and()
        while self.accept("XOR"):
            a, b = left, self._and()
            left = lambda r, a=a, b=b: bool(_truth(a(r))) != bool(_truth(b(r)))  # noqa: E731
        return left

    def _and(self) -> Eval:
        left = self._not()
        while self.accept("AND"):
            a, b = left, self._not()
            left = lambda r, a=a, b=b: bool(_truth(a(r)) and _truth(b(r)))  # noqa: E731
        return left

    def _not(self) -> Eval:
        if self.accept("NOT"):
            inner = self._not()
            return lambda r: _not(inner(r))
        return self._comparison()

    def _comparison(self) -> Eval:
        left = self._sum()
        if op := self.accept(*_COMPARE):
            right, test = self._sum(), _COMPARE[op]

            def check(r: Row) -> bool | None:
                a, b = left(r), right(r)
                if isinstance(a, list) or isinstance(b, list):  # a multivalue field is equal to any of its values
                    found = [cells.compare(x, y) for x in cells.each(a) for y in cells.each(b)]
                    return not any(c == 0 for c in found) if op in ("!=", "<>") else any(test(c) for c in found if c is not None)
                c = cells.compare(a, b)
                return None if c is None else test(c)
            return check
        if self.accept("LIKE"):
            right, like = self._sum(), FUNCTIONS["like"][2]
            return lambda r: like(self.now, left(r), right(r))
        if self.accept("IN"):
            items = self._arguments()
            return lambda r: _in(left(r), [f(r) for f in items])
        return left

    def _sum(self) -> Eval:
        left = self._product()
        while op := self.accept("+", "-", "."):
            a, b = left, self._product()
            left = lambda r, op=op, a=a, b=b: _arithmetic(op, a(r), b(r))  # noqa: E731
        return left

    def _product(self) -> Eval:
        left = self._unary()
        while op := self.accept("*", "/", "%"):
            a, b = left, self._unary()
            left = lambda r, op=op, a=a, b=b: _arithmetic(op, a(r), b(r))  # noqa: E731
        return left

    def _unary(self) -> Eval:
        if self.accept("-"):
            inner = self._unary()
            return lambda r: _arithmetic("-", 0, inner(r))
        return self._primary()

    def _primary(self) -> Eval:
        if self.i >= len(self.toks):
            raise SplError("the expression ends too early")
        kind, value = self.toks[self.i]
        self.i += 1
        if kind == "str":
            return lambda _r, v=unquote(value): v
        if kind == "num":
            return lambda _r, v=cells.number(value): v
        if kind == "field":
            return lambda r, f=value[1:-1]: r.get(f)
        if value == "(":
            inner = self.expr()
            self.expect(")")
            return inner
        if kind != "word" or (value.upper() in _WORDS and not (value.upper() in ("LIKE", "IN") and self.at("("))):
            raise SplError(f"the expression is malformed: unexpected '{value}'")
        if self.at("("):
            return self._call(value)
        if value.lower() in ("true", "false"):
            return lambda _r, v=value.lower() == "true": v
        return lambda r: r.get(value)

    def _arguments(self) -> list[Eval]:
        self.expect("(")
        out: list[Eval] = []
        while not self.accept(")"):
            out.append(self.expr())
            if not self.at(")"):
                self.expect(",")
        return out

    def _call(self, name: str) -> Eval:
        start, args, now = self.i, self._arguments(), self.now
        key = name.lower()
        if key == "if" and len(args) == 3:
            return lambda r: args[1](r) if _truth(args[0](r)) else args[2](r)
        if key in ("case", "validate") and args and len(args) % 2 == 0:
            pairs, wanted = list(zip(args[::2], args[1::2], strict=True)), key == "case"
            return lambda r: next((v(r) for c, v in pairs if bool(_truth(c(r))) is wanted), None)
        if key == "coalesce" and args:
            return lambda r: next((v for f in args if (v := f(r)) is not None), None)
        if key == "in" and len(args) > 1:
            return lambda r: _in(args[0](r), [f(r) for f in args[1:]])
        if key == "searchmatch" and len(args) == 1:
            return lambda r: terms.compile_search(cells.text(args[0](r))).test(r)
        if key == "mvfilter" and len(args) == 1:
            fields = {(v[1:-1] if k == "field" else v) for k, v in self.toks[start:self.i] if k in ("field", "word")}
            return lambda r: _mvfilter(r, fields, args[0])
        if key not in FUNCTIONS:
            raise SplError(f"the function '{name}' is not supported by the simulator"
                           if key not in ("if", "case", "validate", "mvfilter", "searchmatch", "coalesce", "in")
                           else f"the arguments of '{name}' are invalid")
        low, high, fn = FUNCTIONS[key]
        if not low <= len(args) <= high:
            raise SplError(f"the arguments of '{name}' are invalid")
        return lambda r: fn(now, *(a(r) for a in args))


def _in(v: Any, items: list[Any]) -> bool | None:
    return None if v is None else any(cells.compare(x, i) == 0 for x in cells.each(v) for i in items)


def _mvfilter(r: Row, fields: set[str], test: Eval) -> Any:
    name = next((f for f in fields if f in r), None)
    return None if name is None else cells.one_or_many([x for x in cells.each(r[name]) if _truth(test({**r, name: x}))])


def compile_expression(text: str, now: float) -> Eval:
    if not text.strip():
        raise SplError("an expression is missing")
    return Parser(text, now).whole()


def condition(text: str, now: float) -> Callable[[Row], bool]:
    test = compile_expression(text, now)
    return lambda r: _truth(test(r)) is True


def assignments(text: str, now: float) -> list[tuple[str, Eval]]:
    """`a=…, b=…` of eval."""
    out = []
    for part in split_commas(text):
        m = re.match(r"""\s*(?:"([^"]+)"|'([^']+)'|([\w.:{}@-]+))\s*=(?!=)(.*)""", part, re.S)
        if not m:
            raise SplError("eval needs <field>=<expression>")
        out.append((next(g for g in m.groups()[:3] if g), compile_expression(m.group(4), now)))
    return out


def split_commas(text: str) -> list[str]:
    """At the commas outside quotes and parentheses."""
    out, depth, quote, last, i = [], 0, "", 0, 0
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == "\\":
                i += 1
            elif ch == quote:
                quote = ""
        elif ch in "\"'":
            quote = ch
        elif ch in "()":
            depth += 1 if ch == "(" else -1
        elif ch == "," and depth == 0:
            out.append(text[last:i])
            last = i + 1
        i += 1
    out.append(text[last:])
    if depth or quote:
        raise SplError("unbalanced quotes or parentheses")
    return out
