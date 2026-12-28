"""The texts of a proposed verdict as the model gives them, made fit to be read: without pieces of the tool call that
ended up inside them, and never cut in the middle of a word."""

import re
from typing import Any

# The rest of an object the model closed inside a text: `…for the organization.", "steps": [6, 13]}`.
LEFTOVER = re.compile(r'"\s*,\s*"\w+"\s*:\s*[^{}]*\}[\s}\]"]*$')
# The steps of the investigation in brackets, `(step 1, step 2)`: the evidence cites them, a text to read does not.
STEPS = re.compile(r"[ \t]*[(\[]\s*(?:steps?|pass[oi])\s*\d+"
                   r"(?:\s*(?:,|;|and|e|–|-)\s*(?:(?:steps?|pass[oi])\s*)?\d+)*\s*[)\]]",
                   re.IGNORECASE)
# Several in a row, `(step 1), (step 2)`, with the commas between them.
STEPS_IN_A_ROW = re.compile(rf"{STEPS.pattern}(?:[ \t]*[,;]?{STEPS.pattern})*", re.IGNORECASE)
SENTENCE_END = re.compile(r"[.!?](?=\s|$)")


def text(value: Any, limit: int) -> str:
    """A text field, at most `limit` characters long."""
    if isinstance(value, dict):  # an object where a text belongs: its first text
        value = next((x for x in value.values() if isinstance(x, str)), "")
    out = str(value or "").strip()
    if out.count("}") > out.count("{"):  # an object quoted whole (a log line) stays
        out = LEFTOVER.sub("", out).rstrip()
    out = STEPS_IN_A_ROW.sub("", out)
    return shorten(out, limit)


def shorten(value: str, limit: int) -> str:
    """A long text up to its last whole sentence, else its last whole word."""
    if len(value) <= limit:
        return value
    head = value[:limit]
    ends = [m.end() for m in SENTENCE_END.finditer(head)]
    if ends and ends[-1] >= limit // 2:
        return head[:ends[-1]]
    return head[:limit - 1].rsplit(None, 1)[0].rstrip(",;:") + "…"
