"""A small subset of UDM search, enough for the Google SecOps connector and the investigation agent's queries against
a simulated SecOps instance.

    <field> <op> <value>     fields in snake_case (metadata.event_type, principal.ip, target.user.userid, …), or a grouped
                             field (ip, hostname, user, email, domain, hash, file_path), which reads all those of its kind;
                             op: =  !=  >  >=  <  <=;  value: "text" or /regex/ (then nocase), number, true / false
    <field> IN ("a", "b")    any of them
    any / all <field> …      for a repeated field
    re.regex(field, "…")     strings.to_lower(field) and strings.to_upper(field) in place of a field,
                             net.ip_in_range_cidr(field, "10.0.0.0/8"), strings.contains / starts_with / ends_with (field, "…")
    joined by AND / OR, NOT, parentheses; conditions side by side are all needed

Events are UDM in the API's JSON form (camelCase). A repeated field matches when any of its values matches. Anything
else is refused with `UdmError`, which the emulator turns into a 400. Not a validator of real UDM search.
"""

import ipaddress
import re
from collections.abc import Callable
from datetime import datetime
from typing import Any

Event = dict[str, Any]


class UdmError(Exception):
    pass


_TOKEN = re.compile(r"""\s*(?:(?P<str>"(?:[^"\\]|\\.)*")|(?P<re>/(?:[^/\\]|\\.)+/)|(?P<op>!=|>=|<=|=|>|<|\(|\)|,)|"""
                    r"""(?P<num>-?\d+(?:\.\d+)?)|(?P<word>\$?[A-Za-z_][A-Za-z0-9_.]*))""")
_NOUNS = ("principal", "src", "target", "observer", "intermediary", "about")
_FILES = ("target.file", "target.process.file", "principal.process.file", "src.file")
GROUPED = {
    "ip": [f"{n}.ip" for n in _NOUNS],
    "hostname": [f"{n}.hostname" for n in _NOUNS] + ["network.dns.questions.name"],
    "user": [f"{n}.user.{f}" for n in _NOUNS for f in ("userid", "email_addresses", "user_display_name")],
    "email": [f"{n}.user.email_addresses" for n in _NOUNS],
    "domain": ["network.dns.questions.name", *(f"{n}.domain.name" for n in _NOUNS)],
    "hash": [f"{f}.{h}" for f in _FILES for h in ("sha256", "sha1", "md5")],
    "file_path": [f"{f}.full_path" for f in _FILES],
}


def _camel(segment: str) -> str:
    head, *rest = segment.split("_")
    return head + "".join(p[:1].upper() + p[1:] for p in rest)


def values(event: Event, path: str) -> list[Any]:
    """The values at a dotted snake_case path; lists are walked."""
    current: list[Any] = [event]
    for seg in path.split("."):
        nxt: list[Any] = []
        for c in current:
            if isinstance(c, list):
                c = [x for x in c]
            items = c if isinstance(c, list) else [c]
            for item in items:
                if isinstance(item, dict):
                    v = item.get(_camel(seg), item.get(seg))
                    if v is not None:
                        nxt.extend(v if isinstance(v, list) else [v])
        current = nxt
    return current


def _tokens(text: str) -> list[tuple[str, str]]:
    out, pos, text = [], 0, text.strip()
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            raise UdmError(f"unsupported syntax near: {text[pos:pos + 20]!r}")
        out.append((m.lastgroup or "", m.group(m.lastgroup or "")))
        pos = m.end()
    return out


def _compare(found: list[Any], op: str, kind: str, raw: str, nocase: bool) -> bool:
    if kind == "re":
        rx = re.compile(raw[1:-1], re.IGNORECASE if nocase else 0)
        hit = any(rx.search(str(v)) for v in found)
        return hit if op == "=" else not hit
    if kind == "num":
        target: Any = float(raw)
        try:
            nums = [float(v) for v in found]
        except (TypeError, ValueError):
            return op == "!="
        if op in ("=", "!="):
            hit = target in nums
            return hit if op == "=" else not hit
        return any({">": n > target, ">=": n >= target, "<": n < target, "<=": n <= target}[op] for n in nums)
    text = _unquoted(raw)
    if op in ("=", "!="):
        hit = any((str(v).lower() == text.lower()) if nocase else str(v) == text for v in found)
        if text == "" and op == "!=":
            return bool([v for v in found if str(v) != ""])
        return hit if op == "=" else not hit
    return any({">": str(v) > text, ">=": str(v) >= text, "<": str(v) < text, "<=": str(v) <= text}[op] for v in found)


def _unquoted(raw: str) -> str:
    """A backslash escapes a quote or another one: a path is written with two."""
    return re.sub(r'\\(["\\])', r"\1", raw[1:-1])


def _in_range(value: Any, network: str) -> bool:
    try:
        return ipaddress.ip_address(str(value)) in ipaddress.ip_network(network, strict=False)
    except ValueError:
        return False


def _seconds(value: Any) -> Any:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return value


_CHECKS: dict[str, Callable[[Any, str], bool]] = {
    "re.regex": lambda v, x: re.search(x, str(v)) is not None,
    "net.ip_in_range_cidr": _in_range,
    "strings.contains": lambda v, x: x in str(v),
    "strings.starts_with": lambda v, x: str(v).startswith(x),
    "strings.ends_with": lambda v, x: str(v).endswith(x),
}
_CHANGES: dict[str, Callable[[Any], Any]] = {
    "strings.to_lower": lambda v: str(v).lower(), "strings.to_upper": lambda v: str(v).upper()}
Test = Callable[[Event], bool]
Read = Callable[[Event], list[Any]]


class _Parser:
    def __init__(self, text: str) -> None:
        self.toks, self.i = _tokens(text), 0

    def peek(self) -> tuple[str, str]:
        return self.toks[self.i] if self.i < len(self.toks) else ("", "")

    def take(self) -> tuple[str, str]:
        if self.i >= len(self.toks):
            raise UdmError("incomplete condition")
        self.i += 1
        return self.toks[self.i - 1]

    def word(self, *names: str) -> bool:
        kind, value = self.peek()
        return kind == "word" and value.upper() in names

    def accept(self, *names: str) -> bool:
        found = self.word(*names)
        self.i += found
        return found

    def expect(self, value: str) -> None:
        if self.take()[1] != value:
            raise UdmError(f"expected {value}")

    def whole(self) -> Test:
        test = self.either()
        if self.i < len(self.toks):
            raise UdmError(f"unexpected {self.toks[self.i][1]!r}")
        return test

    def either(self) -> Test:
        parts = [self.both()]
        while self.accept("OR"):
            parts.append(self.both())
        return lambda e: any(p(e) for p in parts)

    def both(self) -> Test:
        parts = [self.one()]
        while self.accept("AND") or (self.i < len(self.toks) and not self.word("OR") and self.peek() != ("op", ")")):
            parts.append(self.one())
        return lambda e: all(p(e) for p in parts)

    def one(self) -> Test:
        if self.accept("NOT"):
            inner = self.one()
            return lambda e: not inner(e)
        if self.peek() == ("op", "("):
            self.i += 1
            inner = self.either()
            if self.take()[1] != ")":
                raise UdmError("missing )")
            return inner
        if self.peek()[1] in _CHECKS and self.toks[self.i + 1:self.i + 2] == [("op", "(")]:
            return self.checked()
        every = self.word("ALL")
        self.accept("ANY", "ALL")
        return self.compared(self.field(), every)

    def field(self) -> Read:
        kind, value = self.take()
        if value in _CHANGES and self.peek() == ("op", "("):
            self.i += 1
            inner, change = self.field(), _CHANGES[value]
            self.expect(")")
            return lambda e: [change(v) for v in inner(e)]
        name = re.sub(r"^\$?e\.(?:udm\.)?|^udm\.", "", value)
        if kind == "word" and name.lower() in GROUPED:
            paths = GROUPED[name.lower()]
            return lambda e: [v for p in paths for v in values(e, p)]
        if kind != "word" or "." not in name:
            raise UdmError(f"expected a UDM field, found {value!r}")
        if self.peek() == ("op", "("):
            raise UdmError(f"function not supported by the simulator: {value}()")
        if name in ("metadata.event_timestamp.seconds", "metadata.eventTimestamp.seconds"):
            return lambda e: [_seconds(v) for v in values(e, "metadata.event_timestamp")]
        return lambda e: values(e, name)

    def checked(self) -> Test:
        check = _CHECKS[self.take()[1]]
        self.expect("(")
        read = self.field()
        self.expect(",")
        kind, raw = self.take()
        if kind not in ("str", "re"):
            raise UdmError(f"unsupported value {raw!r}")
        text = _unquoted(raw) if kind == "str" else raw[1:-1]
        if check is _CHECKS["re.regex"]:
            re.compile(text)
        self.expect(")")
        if self.peek() == ("op", "=") and self.toks[self.i + 1:self.i + 2] in ([("word", "true")], [("word", "false")]):
            wanted = self.toks[self.i + 1][1] == "true"
            self.i += 2
            return lambda e: any(check(v, text) for v in read(e)) is wanted
        return lambda e: any(check(v, text) for v in read(e))

    def compared(self, read: Read, every: bool) -> Test:
        if self.accept("IN"):
            self.expect("(")
            items = []
            while self.peek() != ("op", ")"):
                items.append(self.value())
                if self.peek() == ("op", ","):
                    self.i += 1
            self.i += 1
            nocase = self.accept("NOCASE")
            return lambda e: any(_compare(read(e), "=", k, r, nocase) for k, r in items)
        kind, op = self.take() if self.i < len(self.toks) else ("", "")
        if kind != "op" or op in ("(", ")", ","):
            raise UdmError("expected an operator after the field")
        vkind, raw = self.value()
        nocase = self.accept("NOCASE")
        if every:
            return lambda e: bool(found := read(e)) and all(_compare([v], op, vkind, raw, nocase) for v in found)
        return lambda e: _compare(read(e), op, vkind, raw, nocase)

    def value(self) -> tuple[str, str]:
        kind, raw = self.take() if self.i < len(self.toks) else ("", "")
        if not kind:
            raise UdmError("missing value")
        if kind == "word" and "." not in raw:
            return "str", f'"{raw}"'  # true, false or the name of an enumeration, without quotes
        if kind not in ("str", "re", "num"):
            raise UdmError(f"unsupported value {raw!r}")
        if kind == "re":
            re.compile(raw[1:-1])  # an invalid one is refused here, not at the first event
        return kind, raw


def compile_query(text: str) -> Test:
    try:
        return _Parser(text).whole()
    except re.error as exc:
        raise UdmError(f"invalid regex: {exc}") from exc
