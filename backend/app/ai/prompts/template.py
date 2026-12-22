"""From a prompt's text to what is sent: `[[if name]] ... [[end]]` parts kept or dropped (`[[if not name]]` for the
opposite, no nesting), then `{name}` variables filled in, in one pass (a value is never read as a template)."""

import re
from collections.abc import Collection, Mapping
from typing import Any

from app.core.errors import Invalid

BLOCK = re.compile(r"\[\[if (not )?([a-z_]+)\]\](.*?)\[\[end\]\]", re.DOTALL)
MARK = re.compile(r"\[\[.*?\]\]")
VARIABLE = re.compile(r"\{([a-z_]+)\}")


def render(text: str, values: Mapping[str, Any], conditions: Collection[str] = ()) -> str:
    kept = BLOCK.sub(lambda m: m.group(3).strip("\n") if (m.group(2) in conditions) != bool(m.group(1)) else "", text)
    kept = re.sub(r"\n{3,}", "\n\n", kept).strip()
    return VARIABLE.sub(lambda m: str(values[m.group(1)]) if m.group(1) in values else m.group(0), kept)


def check(text: str, variables: Collection[str], conditions: Collection[str], required: Collection[str]) -> None:
    """Refuses a text that would not be sent as its author means: a mistyped variable or condition, an open part."""
    used = set(VARIABLE.findall(text))
    if unknown := sorted(used - set(variables)):
        raise Invalid("prompt_unknown_variable", f"Unknown variable: {', '.join(unknown)}.", field="text",
                      names=", ".join("{" + x + "}" for x in unknown))
    if missing := sorted(set(required) - used):
        raise Invalid("prompt_missing_variable", f"Required variable missing: {', '.join(missing)}.", field="text",
                      names=", ".join("{" + x + "}" for x in missing))
    blocks = [m for m in BLOCK.finditer(text)]
    bad = [m.group(2) for m in blocks if m.group(2) not in conditions or "[[if" in m.group(3)]
    left = MARK.findall(BLOCK.sub("", text))
    if bad or left:
        raise Invalid("prompt_invalid_condition", "A conditional part is unknown, nested or not closed.", field="text",
                      names=", ".join([*(f"[[if {x}]]" for x in bad), *left]))
