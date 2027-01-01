"""The arguments of a command: options (`limit=5`), lists of fields and `by`."""

import re

from simulator.spl.errors import SplError

_FIELD = re.compile(r"""\s*,?\s*(?:"([^"]+)"|'([^']+)'|([\w.:*{}@-]+))""")
_BY = re.compile(r"(?:^|\s)by\s+", re.I)


def options(text: str, *names: str) -> tuple[dict[str, str], str]:
    """The `name=value` of a command, wherever they are outside quotes, and the rest. Any other is refused by what reads it."""
    found: dict[str, str] = {}

    def take(m: re.Match[str]) -> str:
        if m.group(1):
            return m.group(0)
        found[m.group(2).lower()] = m.group(3).strip("\"'")
        return " "
    pattern = rf"""("(?:[^"\\]|\\.)*"|\([^)]*\))|(?<![\w.])({'|'.join(names)})\s*=\s*("[^"]*"|[^\s,]+)"""
    return found, re.sub(pattern, take, text, flags=re.I).strip()


def fields(text: str) -> list[str]:
    out, pos, text = [], 0, text.strip()
    while pos < len(text):
        m = _FIELD.match(text, pos)
        if not m:
            raise SplError(f"unsupported field list: {text!r}")
        out.append(next(g for g in m.groups() if g))
        pos = m.end()
    if not out:
        raise SplError("a list of fields is missing")
    return out


def split_by(text: str) -> tuple[str, str]:
    """What comes before `by`, and after."""
    m = _BY.search(text)
    return (text[:m.start()], text[m.end():]) if m else (text, "")


def whole(text: str, default: int) -> int:
    if not text:
        return default
    if not text.isdigit():
        raise SplError(f"a whole number is expected, not '{text}'")
    return int(text)


def yes(value: str | None, default: bool = False) -> bool:
    return default if value is None else value.lower() in ("t", "true", "1")
