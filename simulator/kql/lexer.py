"""KQL tokens.

- strings: `"..."`, `'...'` (backslash escapes), verbatim `@"..."` / `@'...'`;
- datetimes: `datetime(2026-12-16T23:15:00Z)`, `datetime(2026-12-16)`, `datetime("...")` and bare ISO
  datetimes (`2026-12-16T23:15:00`, `2026-12-16`); a naive datetime is UTC;
- timespans: a number with a unit: `100ms`, `10s`, `30m`, `30min`, `1h`, `7d` (also the long unit names);
- numbers: `42` (long), `0.5` (real);
- symbols: `..  ==  !=  <>  =~  !~  >=  <=  >  <  =  (  )  [  ]  ,  .  +  -  *  /  %`;
- words: names, keywords and operators, with their negated (`!has`, `!between`) and case-insensitive
  (`in~`, `!in~`) forms. A dotted name (`LocationDetails.city`) is a word, `.`, a word.

Comments (`//`) are removed before tokenizing (`simulator.querytext.strip_line_comments`).
"""

import re
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from simulator.kql.errors import KqlError
from simulator.kql.values import parse_datetime

_UNITS = {
    "d": "days", "day": "days", "days": "days",
    "h": "hours", "hr": "hours", "hrs": "hours", "hour": "hours", "hours": "hours",
    "m": "minutes", "min": "minutes", "minute": "minutes", "minutes": "minutes",
    "s": "seconds", "sec": "seconds", "second": "seconds", "seconds": "seconds",
    "ms": "milliseconds", "milli": "milliseconds", "millis": "milliseconds", "millisecond": "milliseconds",
    "milliseconds": "milliseconds", "microsecond": "microseconds", "microseconds": "microseconds",
    "tick": "ticks", "ticks": "ticks",
}
_UNIT_RE = "|".join(sorted(_UNITS, key=len, reverse=True))
_ISO = r"\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)?(?:Z|[+-]\d{2}:\d{2})?"
_TOKEN = re.compile(
    r"\s*(?:"
    r"""(?P<vstr>@"[^"]*"|@'[^']*')"""
    r"""|(?P<str>"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')"""
    r"|datetime\s*\(\s*(?P<dt>[^)]*?)\s*\)"
    rf"|(?P<iso>{_ISO})(?![\w:.-])"
    rf"|(?P<span>\d+(?:\.\d+)?)(?P<unit>{_UNIT_RE})(?!\w)"
    r"|(?P<num>\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)(?![A-Za-z_])"
    r"|(?P<op>\.\.|==|!=|<>|=~|!~|>=|<=|[<>=()\[\],.+\-*/%])"
    r"|(?P<word>!?[A-Za-z_]\w*~?))")


@dataclass(frozen=True)
class Token:
    kind: str  # str | num | span | dt | op | word
    value: Any
    text: str


def _span(number: str, unit: str) -> timedelta:
    name, amount = _UNITS[unit], float(number)
    if name == "ticks":
        return timedelta(microseconds=amount / 10)
    return timedelta(**{name: amount})


def _word(raw: str) -> str:
    if raw.endswith("~") and raw.rstrip("~").lstrip("!") != "in":
        raise KqlError(f"unsupported syntax near: {raw!r}")
    return raw


def tokenize(text: str) -> list[Token]:
    out, pos, text = [], 0, text.rstrip()
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            raise KqlError(f"unsupported syntax near: {text[pos:pos + 25].strip()!r}")
        raw = m.group(0).strip()
        if m.group("vstr") is not None:
            out.append(Token("str", m.group("vstr")[2:-1], raw))
        elif m.group("str") is not None:
            body = m.group("str")[1:-1]
            out.append(Token("str", re.sub(r"\\(.)", lambda e: {"n": "\n", "t": "\t", "r": "\r"}.get(
                e.group(1), e.group(1)), body), raw))
        elif m.group("dt") is not None:
            out.append(Token("dt", parse_datetime(m.group("dt")), raw))
        elif m.group("iso") is not None:
            out.append(Token("dt", parse_datetime(m.group("iso")), raw))
        elif m.group("span") is not None:
            out.append(Token("span", _span(m.group("span"), m.group("unit")), raw))
        elif m.group("num") is not None:
            n = m.group("num")
            out.append(Token("num", int(n) if n.isdigit() else float(n), raw))
        elif m.group("op") is not None:
            out.append(Token("op", "!=" if raw == "<>" else raw, raw))
        else:
            out.append(Token("word", _word(m.group("word")), raw))
        pos = m.end()
    return out
