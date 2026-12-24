"""What a model's API may answer, or refuse, without the investigation being lost."""

import json
import uuid
from types import SimpleNamespace

import httpx
import pytest

from app.ai import adapt, engine, llm
from app.ai.providers import ProviderAccess
from tests.test_investigation import Fakes, _triage, simulated  # noqa: F401  (fixture)
from tests.test_llm_stream import sse
from tests.test_verdict_check import _start

TOOL = {"name": "report", "description": "d", "parameters": {"type": "object", "properties": {"ok": {"type": "boolean"}}}}


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    adapt.forget()
    monkeypatch.setattr(engine, "RETRY_AFTER_S", 0)
    yield
    adapt.forget()


def _p(kind: str = "openai_compatible", window: int = 128_000) -> ProviderAccess:
    return ProviderAccess(uuid.uuid4(), "Model", kind, "m-1", "http://llm.local/v1", None, window, "sk")


async def _ask(server, kind: str = "openai_compatible", messages: list | None = None) -> llm.Reply:
    return await llm.chat(_p(kind), messages or [{"role": "user", "content": "go"}], [TOOL],
                          transport=httpx.MockTransport(server))


async def test_anthropic_is_never_sent_an_empty_message():
    """A reply cut before its first word leaves an empty message: Anthropic refuses the whole conversation for it."""
    sent = {}

    def server(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        return httpx.Response(200, json={"content": [], "stop_reason": "model_context_window_exceeded", "usage": {}})
    reply = await _ask(server, "anthropic", [
        {"role": "user", "content": "go"}, {"role": "assistant", "content": ""}, {"role": "user", "content": "Shorter."},
        {"role": "assistant", "content": "\n", "tool_calls": [{"id": "t", "name": "report", "arguments": {}}]},
        {"role": "tool", "tool_call_id": "t", "name": "report", "content": "{}"}])
    assert [m["role"] for m in sent["messages"]] == ["user", "user", "assistant", "user"]
    assert [b["type"] for b in sent["messages"][2]["content"]] == ["tool_use"]
    assert reply.truncated
