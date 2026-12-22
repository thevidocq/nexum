"""A tool's descriptions as one editable text: a `[tool]` section with what the tool does, then one `[field]` section
per described field (`events.title`: the field of an item). The names, types and allowed values stay in the code: the
answer of the model is read by them."""

import json
import re
from collections.abc import Iterator
from typing import Any

from app.core.errors import Invalid

HEADER = re.compile(r"^\[([a-z_]+(?:\.[a-z_]+)*)\][ \t]*$", re.MULTILINE)
TOOL = "tool"


def parse(text: str) -> dict[str, str]:
    parts = HEADER.split(text)
    return {parts[i]: parts[i + 1].strip() for i in range(1, len(parts), 2)}


def fields(node: dict[str, Any], path: str = "") -> Iterator[tuple[str, dict[str, Any]]]:
    """Every field of a tool's parameters with its path; the items of a list have the list's path."""
    for name, child in (node.get("properties") or {}).items():
        at = f"{path}.{name}" if path else name
        yield at, child
        yield from fields(child["items"] if child.get("type") == "array" else child, at)


def describe(tool: dict[str, Any], texts: dict[str, str]) -> dict[str, Any]:
    """The tool with its descriptions. A section for a field the tool does not have (of an older release) is ignored."""
    out = json.loads(json.dumps(tool))  # a full copy: fields may share one object
    out["description"] = texts.get(TOOL, "")
    for path, node in fields(out["parameters"]):
        if texts.get(path):
            node["description"] = texts[path]
    return out


def check(text: str, tool: dict[str, Any]) -> None:
    names = HEADER.findall(text)
    known = {TOOL, *(p for p, _ in fields(tool["parameters"]))}
    wrong = [n for i, n in enumerate(names) if n not in known or n in names[:i]]
    if wrong:
        raise Invalid("prompt_unknown_field", f"Unknown or repeated section: {', '.join(wrong)}.", field="text",
                      names=", ".join(f"[{x}]" for x in wrong))
    if not parse(text).get(TOOL) or HEADER.split(text)[0].strip():
        raise Invalid("prompt_tool_section", "The text starts with a [tool] section saying what the tool does.",
                      field="text")
