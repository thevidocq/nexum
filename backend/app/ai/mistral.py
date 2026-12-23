"""Where Mistral's API differs from the OpenAI Chat Completions it follows (app/ai/llm.py): the ids of the tool calls,
the order of the messages, and a reply given in parts when the model reasons."""

import hashlib
import re
from typing import Any

URL = "https://api.mistral.ai/v1"
CALL_ID = re.compile(r"[a-zA-Z0-9]{9}")


def call_id(given: str) -> str:
    """The id of a tool call as Mistral takes it: nine letters or digits, always the same for the same id."""
    return given if CALL_ID.fullmatch(given) else hashlib.sha256(given.encode()).hexdigest()[:9]


def conversation(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The OpenAI messages as Mistral accepts them: no user message right after a tool's result (its text goes at the
    end of the result) and no assistant message without a text or a call."""
    out: list[dict[str, Any]] = []
    for m in messages:
        if m["role"] == "assistant" and not m.get("content") and not m.get("tool_calls"):
            continue
        m = dict(m)
        if m.get("tool_calls"):
            m["tool_calls"] = [{**c, "id": call_id(c["id"])} for c in m["tool_calls"]]
            m["content"] = m.get("content") or ""
        if m["role"] == "tool":
            m["tool_call_id"] = call_id(m["tool_call_id"])
        if m["role"] == "user" and out and out[-1]["role"] == "tool":
            out[-1]["content"] += f"\n\n{m['content']}"
            continue
        out.append(m)
    return out


def usable(model: dict[str, Any]) -> bool:
    """A model of the list that chats. Whether it calls tools is not asked: the list can lag behind for a new model, and
    one that cannot says so at the first request."""
    can = model.get("capabilities")
    return not isinstance(can, dict) or bool(can.get("completion_chat", True))
