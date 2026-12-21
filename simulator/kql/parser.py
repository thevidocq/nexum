"""KQL scalar expressions: parsed from tokens into `Expr` objects that evaluate on one row.

Grammar, loosest first:

    expr       := and ('or' and)*
    and        := comparison ('and' comparison)*
    comparison := additive [ op additive                  ==  !=  <>  <  <=  >  >=  =~  !~  has  contains ...
                           | listop '(' expr, ... ')'     in  !in  in~  !in~  has_any  has_all
                           | ['!']'between' '(' additive '..' additive ')'
                           | 'matches' 'regex' additive ]
    additive   := term (('+' | '-') term)*
    term       := unary (('*' | '/' | '%') unary)*
    unary      := '-' unary | primary
    primary    := literal | '(' expr ')' | function '(' expr, ... ')' | 'dynamic' '(' literal ')'
                | column ('.' name | '[' string ']')*

A column must exist in the table at that point of the query (`Scope.columns`), or the query fails with
"Failed to resolve scalar expression named 'X'"; a dotted name reads inside a dynamic (dict) column and is
null when the key is missing. A scope without columns (SPL's `where`) takes any name as a column.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from simulator.kql import operators, values
from simulator.kql.aggregates import AGGREGATES, Aggregate
from simulator.kql.errors import KqlError, unresolved
from simulator.kql.functions import SCALAR
from simulator.kql.lexer import Token, tokenize

Row = dict[str, Any]
_LIST_OPS = {"in", "!in", "in~", "!in~", "has_any", "has_all"}
_COMPARE = {"==", "!=", "<", "<=", ">", ">=", "=~", "!~"}
_KEYWORDS = {"and", "or", "by", "asc", "desc", "nulls", "between", "matches", "regex"}


@dataclass
class Expr:
    fn: Callable[[Row], Any]
    name: str | None = None  # the column name KQL gives the expression when it is not named


@dataclass
class Scope:
    columns: set[str] | None  # None: any name is a column
    now: datetime


def _const(v: Any) -> Expr:
    return Expr(lambda _row: v)


def _is_binary(op: str) -> bool:
    return op in operators.BINARY or (operators.negated(op) or "") in operators.BINARY


class Parser:
    def __init__(self, text: str, scope: Scope) -> None:
        self.toks: list[Token] = tokenize(text)
        self.i = 0
        self.scope = scope

    # --- token access -----------------------------------------------------------------------------------

    def peek(self, ahead: int = 0) -> Token | None:
        j = self.i + ahead
        return self.toks[j] if j < len(self.toks) else None

    def at(self, *words: str, ahead: int = 0) -> bool:
        tok = self.peek(ahead)
        return tok is not None and tok.kind in ("op", "word") and tok.value in words

    def accept(self, *words: str) -> bool:
        if self.at(*words):
            self.i += 1
            return True
        return False

    def take(self) -> Token:
        tok = self.peek()
        if tok is None:
            raise KqlError("the expression ends too early")
        self.i += 1
        return tok

    def expect(self, word: str) -> None:
        tok = self.take()
        if tok.kind not in ("op", "word") or tok.value != word:
            raise KqlError(f"expected '{word}', found {tok.text!r}")

    def done(self) -> bool:
        return self.i >= len(self.toks)

    def end(self) -> None:
        if not self.done():
            raise KqlError(f"unexpected {self.toks[self.i].text!r}")

    def name(self) -> str:
        tok = self.take()
        if tok.kind != "word" or tok.value.startswith("!"):
            raise KqlError(f"expected a name, found {tok.text!r}")
        return tok.value

    def integer(self) -> int:
        tok = self.take()
        if tok.kind != "num" or not isinstance(tok.value, int):
            raise KqlError(f"expected a whole number, found {tok.text!r}")
        return tok.value

    # --- lists -------------------------------------------------------------------------------------------

    def assigned_name(self) -> str | None:
        """`name =` before an expression (not `==`)."""
        tok = self.peek()
        if tok is not None and tok.kind == "word" and self.at("=", ahead=1):
            self.i += 2
            return tok.value
        return None

    def named_list(self) -> list[tuple[str, Expr]]:
        """`[name =] expr, ...`; an unnamed expression takes its column's name, or Column1, Column2, ..."""
        out, n = [], 0
        while True:
            name = self.assigned_name()
            e = self.expr()
            if not name and not e.name:
                n += 1
            out.append((name or e.name or f"Column{n}", e))
            if not self.accept(","):
                return out

    # --- expressions -------------------------------------------------------------------------------------

    def expr(self) -> Expr:
        parts = [self._and()]
        while self.accept("or"):
            parts.append(self._and())
        if len(parts) == 1:
            return parts[0]
        fns = [p.fn for p in parts]
        return Expr(lambda r: any(f(r) is True for f in fns))

    def _and(self) -> Expr:
        parts = [self._comparison()]
        while self.accept("and"):
            parts.append(self._comparison())
        if len(parts) == 1:
            return parts[0]
        fns = [p.fn for p in parts]
        return Expr(lambda r: all(f(r) is True for f in fns))

    def _comparison(self) -> Expr:
        left = self._additive()
        tok = self.peek()
        if tok is None or tok.kind not in ("op", "word"):
            return left
        op, lf = tok.value, left.fn
        if op in _LIST_OPS:
            self.i += 1
            items = self._list()
            test = operators.LIST[op.lstrip("!")]
            positive = not op.startswith("!")
            return Expr(lambda r: test(lf(r), [f(r) for f in items]) is positive)
        if op in ("between", "!between"):
            self.i += 1
            self.expect("(")
            low = self._additive().fn
            self.expect("..")
            if self.at(")"):
                raise KqlError("between needs both ends: between (a .. b)")
            high = self._additive().fn
            self.expect(")")
            positive = op == "between"
            return Expr(lambda r: operators.between(lf(r), low(r), high(r)) is positive)
        if op == "matches":
            self.i += 1
            self.expect("regex")
            pattern = self._additive().fn
            return Expr(lambda r: operators.matches(lf(r), pattern(r)))
        if op in _COMPARE or (tok.kind == "word" and _is_binary(op)):
            self.i += 1
            rf = self._additive().fn
            base = op if op in operators.BINARY else operators.negated(op)
            test = operators.BINARY[base or op]
            positive = base == op
            return Expr(lambda r: test(lf(r), rf(r)) is positive)
        return left

    def _list(self) -> list[Callable[[Row], Any]]:
        self.expect("(")
        items = []
        while not self.accept(")"):
            items.append(self.expr().fn)
            if not self.at(")"):
                self.expect(",")
        return items

    def _additive(self) -> Expr:
        left = self._term()
        while self.at("+", "-"):
            op, lf, rf = self.take().value, left.fn, self._term().fn
            left = Expr(lambda r, op=op, lf=lf, rf=rf: values.arithmetic(op, lf(r), rf(r)))
        return left

    def _term(self) -> Expr:
        left = self._unary()
        while self.at("*", "/", "%"):
            op, lf, rf = self.take().value, left.fn, self._unary().fn
            left = Expr(lambda r, op=op, lf=lf, rf=rf: values.arithmetic(op, lf(r), rf(r)))
        return left

    def _unary(self) -> Expr:
        if self.accept("-"):
            inner = self._unary().fn
            return Expr(lambda r: values.arithmetic("*", inner(r), -1))
        return self._primary()

    def _primary(self) -> Expr:
        tok = self.take()
        if tok.kind in ("str", "num", "span", "dt"):
            return _const(tok.value)
        if tok.kind == "op":
            if tok.value == "(":
                inner = self.expr()
                self.expect(")")
                return inner
            raise KqlError(f"unexpected {tok.text!r}")
        word = tok.value
        if word in ("true", "false"):
            return _const(word == "true")
        if word == "null":
            return _const(None)
        if self.at("("):
            return self._call(word)
        if word.startswith("!") or word in _KEYWORDS or _is_binary(word) or word in _LIST_OPS:
            raise KqlError(f"unexpected {tok.text!r}")
        return self._column(word)

    def _column(self, base: str) -> Expr:
        if self.scope.columns is not None and base not in self.scope.columns:
            raise unresolved(base)
        path: list[str] = []
        while True:
            if self.at(".") and (nxt := self.peek(1)) is not None and nxt.kind == "word":
                self.i += 2
                path.append(nxt.value)
            elif self.at("[") and (nxt := self.peek(1)) is not None and nxt.kind == "str" and self.at("]", ahead=2):
                self.i += 3
                path.append(nxt.value)
            else:
                break
        if not path:
            return Expr(lambda r: r.get(base), base)

        def nested(r: Row) -> Any:
            v = r.get(base)
            for key in path:
                if isinstance(v, str):
                    try:
                        v = json.loads(v)
                    except ValueError:
                        return None
                v = v.get(key) if isinstance(v, dict) else None
            return v
        return Expr(nested, "_".join([base, *path]))

    def _call(self, name: str) -> Expr:
        if name == "dynamic":
            return _const(self._dynamic())
        if name in AGGREGATES:
            raise KqlError(f"{name}() is an aggregation: use it in summarize")
        if name not in SCALAR:
            raise KqlError(f"function not supported by the simulator: {name}()")
        low, high, impl = SCALAR[name]
        args = [e for e in self._args()]
        if not low <= len(args) <= high:
            raise KqlError(f"{name}() takes {low}–{high} arguments, {len(args)} given" if low != high
                           else f"{name}() takes {low} argument(s), {len(args)} given")
        fns, now = [a.fn for a in args], self.scope.now
        label = args[0].name if name in ("bin", "floor") and args else None
        return Expr(lambda r: impl(now, *(f(r) for f in fns)), label)

    def _args(self) -> list[Expr]:
        self.expect("(")
        out = []
        while not self.accept(")"):
            out.append(self.expr())
            if not self.at(")"):
                self.expect(",")
        return out

    def _dynamic(self) -> Any:
        self.expect("(")
        if self.accept("["):
            items = []
            while not self.accept("]"):
                items.append(self.expr().fn({}))
                if not self.at("]"):
                    self.expect(",")
            self.expect(")")
            return items
        v = self.expr().fn({})
        self.expect(")")
        return v

    def aggregate(self, name: str | None) -> Aggregate:
        tok = self.take()
        if tok.kind != "word" or tok.value not in AGGREGATES or not self.at("("):
            raise KqlError(f"summarize needs aggregations such as count(), dcount(x) or make_set(x): found {tok.text!r}")
        low, high, _ = AGGREGATES[tok.value]
        self.expect("(")
        args: list[Expr] = []
        star = False
        while not self.accept(")"):
            if tok.value in ("arg_max", "arg_min") and args and self.accept("*"):
                star = True
            else:
                args.append(self.expr())
            if not self.at(")"):
                self.expect(",")
        if not low <= len(args) <= high and not (star and len(args) == 1):
            raise KqlError(f"{tok.value}() takes {low}–{high} arguments, {len(args)} given")
        return Aggregate(tok.value, args, star, name)
