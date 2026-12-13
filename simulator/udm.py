"""A small subset of UDM search, enough for the Google SecOps connector and the investigation agent's queries against
a simulated SecOps instance.

    <field> <op> <value>     fields in snake_case (metadata.event_type, principal.ip, target.user.userid, …);
                             op: =  !=  >  >=  <  <=;  value: "text" (optionally followed by nocase), /regex/, number
    joined by AND / OR, NOT, parentheses

Events are UDM in the API's JSON form (camelCase). A repeated field matches when any of its values matches. Anything
else is refused with `UdmError`, which the emulator turns into a 400. Not a validator of real UDM search.
"""

import re
from typing import Any

Event = dict[str, Any]


class UdmError(Exception):
    pass


_TOKEN = re.compile(r"""\s*(?:(?P<str>"(?:[^"\\]|\\.)*")|(?P<re>/(?:[^/\\]|\\.)+/)|(?P<op>!=|>=|<=|=|>|<|\(|\))|"""
                    r"""(?P<num>-?\d+(?:\.\d+)?)|(?P<word>[A-Za-z_][A-Za-z0-9_.]*))""")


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
        rx = re.compile(raw[1:-1], re.I if nocase else 0)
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
    text = raw[1:-1].encode().decode("unicode_escape")
    if op in ("=", "!="):
        hit = any((str(v).lower() == text.lower()) if nocase else str(v) == text for v in found)
        if text == "" and op == "!=":
            return bool([v for v in found if str(v) != ""])
        return hit if op == "=" else not hit
    return any({">": str(v) > text, ">=": str(v) >= text, "<": str(v) < text, "<=": str(v) <= text}[op] for v in found)


def compile_query(text: str):
    toks = _tokens(text)

    def atom():
        if not toks:
            raise UdmError("incomplete condition")
        kind, value = toks.pop(0)
        if value == "(":
            inner = expr()
            if not toks or toks.pop(0)[1] != ")":
                raise UdmError("missing )")
            return inner
        if kind == "word" and value.upper() == "NOT":
            inner = atom()
            return lambda e: not inner(e)
        if kind != "word" or "." not in value:
            raise UdmError(f"expected a UDM field, found {value!r}")
        if not toks or toks[0][0] != "op" or toks[0][1] in ("(", ")"):
            raise UdmError(f"expected an operator after {value}")
        op = toks.pop(0)[1]
        if not toks:
            raise UdmError("missing value")
        vkind, raw = toks.pop(0)
        if vkind not in ("str", "re", "num"):
            raise UdmError(f"unsupported value {raw!r}")
        nocase = bool(toks) and toks[0] == ("word", "nocase") and bool(toks.pop(0))
        return lambda e, f=value, o=op, k=vkind, r=raw, n=nocase: _compare(values(e, f), o, k, r, n)

    def conj():
        parts = [atom()]
        while toks and toks[0][0] == "word" and toks[0][1].upper() == "AND":
            toks.pop(0)
            parts.append(atom())
        return lambda e: all(p(e) for p in parts)

    def expr():
        parts = [conj()]
        while toks and toks[0][0] == "word" and toks[0][1].upper() == "OR":
            toks.pop(0)
            parts.append(conj())
        return lambda e: any(p(e) for p in parts)

    pred = expr()
    if toks:
        raise UdmError(f"unexpected {toks[0][1]!r}")
    return pred
