"""A tool call's arguments in the shape its schema declares, whatever the model made of them.

Some models send an array or an object as text (small local ones especially), and some write the signs of their own
call format inside a value (`<parameter name="question_1">Did the user…`), or give the items of a list as arguments of
their own (`question_2`, `question_3`), or a part of an object as text or outside it (the comment of `source_update`).
Read here once, for every tool, so no caller sees any of it and no item is lost."""

import json
import re
from typing import Any

OPEN = re.compile(r'<(?:\w+:)?parameter\s+name="([^"<>]*)"[^<>]*>')
MARKUP = re.compile(r'<(?:\w+:)?parameter\s+name="[^"<>]*"[^<>]*>|</(?:\w+:)?(?:parameter|invoke|function_calls)>')
NUMBERED = re.compile(r"(.+?)_?(\d+)")


def as_schema(value: Any, schema: dict[str, Any]) -> Any:
    kind = schema.get("type")
    if kind == "array":
        return _array(value, schema.get("items") or {})
    if kind == "object":
        if isinstance(value, str):
            value = _decoded(value, dict)
        props = schema.get("properties") or {}
        if isinstance(value, str) and value.strip() and (only := _only_text(schema)):
            value = {only: value}  # an object of one text, given as the text
        if isinstance(value, dict):
            return {k: as_schema(v, props.get(k) or {}) for k, v in _in_place(value, props).items()}
        return value
    if kind == "string" and isinstance(value, str) and MARKUP.search(value):
        return next(iter(_pieces(value)), "")  # what follows belongs to another argument
    return value


def _array(value: Any, items: dict[str, Any]) -> Any:
    if isinstance(value, str):
        value = _decoded(value, list)
    if isinstance(value, str):
        if MARKUP.search(value):
            value = _pieces(value)
        else:
            value = [line.strip().lstrip("-*•").strip() for line in value.splitlines()]
            value = [line for line in value if line]
    if not isinstance(value, list):
        return value
    out = []
    for v in value:  # an item may hold several, each with its sign
        out += _pieces(v) if isinstance(v, str) and items.get("type") == "string" and MARKUP.search(v) else [v]
    return [as_schema(v, items) for v in out]


def _in_place(args: dict[str, Any], props: dict[str, Any]) -> dict[str, Any]:
    """The arguments with those written elsewhere put back where they belong: one inside another's text, and the items
    of a list given one by one."""
    out = dict(args)
    for key in [k for k in out if k not in props]:  # `source_update.comment`, or `comment` beside `source_update`
        parent, _, name = key.rpartition(".")
        parents = [parent] if parent else [p for p, s in props.items() if _only_text(s) == key]
        if len(parents) == 1 and name in ((props.get(parents[0]) or {}).get("properties") or {}):
            inside = as_schema(out.get(parents[0]) or {}, props[parents[0]])
            if isinstance(inside, dict):
                out[parents[0]] = {name: out.pop(key), **{k: v for k, v in inside.items() if v}}
    for value in args.values():
        if isinstance(value, str):
            found = list(OPEN.finditer(value))
            for i, m in enumerate(found):
                end = found[i + 1].start() if i + 1 < len(found) else len(value)
                name, text = m.group(1), MARKUP.sub("", value[m.end():end]).strip()
                if name in props and text and not out.get(name):
                    out[name] = text
    strays: dict[str, list[tuple[int, Any]]] = {}
    for key in [k for k in out if k not in props]:
        if not (m := NUMBERED.fullmatch(key)):
            continue
        name = next((n for n in (m.group(1), f"{m.group(1)}s") if (props.get(n) or {}).get("type") == "array"), None)
        if name:
            strays.setdefault(name, []).append((int(m.group(2)), out.pop(key)))
    for name, items in strays.items():
        first = _array(out.get(name) or [], props[name].get("items") or {})
        out[name] = [*(first if isinstance(first, list) else []), *(v for _, v in sorted(items, key=lambda x: x[0]))]
    return out


def _only_text(schema: dict[str, Any]) -> str | None:
    """The name of an object's property when it has only one, a text."""
    props = schema.get("properties") or {}
    name = next(iter(props), None)
    return name if len(props) == 1 and (props[name] or {}).get("type") == "string" else None


def _pieces(text: str) -> list[str]:
    return [p for p in (x.strip() for x in MARKUP.split(text)) if p]


def _decoded(text: str, kind: type) -> Any:
    """`text` as JSON when it is the JSON of `kind`, else unchanged."""
    try:
        data = json.loads(text, strict=False)  # line breaks written as they are, in a text of more paragraphs
    except ValueError:
        return text
    return data if isinstance(data, kind) else text
