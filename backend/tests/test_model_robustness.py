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


@pytest.mark.parametrize("stream", [True, False])
@pytest.mark.parametrize(("given", "read"), [({"ok": True}, {"ok": True}), ('{"ok": true}', {"ok": True}), ('["a"]', {}),
                                             ('"text"', {}), ("null", {}), ("3", {}), ('{"ok": tr', {})])
async def test_arguments_are_always_an_object(given, read, stream):
    """Given as an object rather than as its text, or not an object at all: never a crash that ends the run."""
    call = {"index": 0, "id": "x", "function": {"name": "report", "arguments": given}}
    usage = {"prompt_tokens": None, "completion_tokens": None}

    def server(request: httpx.Request) -> httpx.Response:
        if stream:
            return sse([{"choices": [{"index": 0, "delta": {"tool_calls": [call]}, "finish_reason": "tool_calls"}],
                         "usage": usage}, "[DONE]"])
        return httpx.Response(200, json={"choices": [{"message": {"tool_calls": [call]}}], "usage": usage})
    reply = await _ask(server)
    assert reply.tool_calls[0]["arguments"] == read and (reply.input_tokens, reply.output_tokens) == (0, 0)


@pytest.mark.parametrize("index", [{}, {"index": 0}])
async def test_two_calls_streamed_without_their_own_index_stay_two(index):
    def part(**function) -> dict:
        return {**index, "function": function}

    def server(request: httpx.Request) -> httpx.Response:
        parts = [{**part(name="report", arguments=""), "id": "a"}, part(arguments='{"ok": '), part(arguments="true}"),
                 {**part(name="report", arguments='{"ok": false}'), "id": "b"}]
        return sse([{"choices": [{"index": 0, "delta": {"tool_calls": [p]}}]} for p in parts] + ["[DONE]"])
    reply = await _ask(server)
    assert [(c["id"], c["name"], c["arguments"]) for c in reply.tool_calls] == [
        ("a", "report", {"ok": True}), ("b", "report", {"ok": False})]


@pytest.mark.parametrize(("message", "code"), [
    ("This model's maximum context length is 128000 tokens. However, your messages resulted in 130000.", "context_exceeded"),
    ("prompt is too long: 210000 tokens > 200000 maximum", "context_exceeded"),
    ("max_tokens is too large: 24000. This model supports at most 16384 completion tokens.", "llm_request_rejected"),
    ("The model `gpt-9` does not exist or you do not have access to it.", "llm_model_not_found"),
    ("Invalid model: mistral-huge", "llm_model_not_found"),
    ("invalid model ID", "llm_model_not_found")])
async def test_a_refusal_says_what_it_is_about(message, code):
    """Every refusal names the model: only one that says it does not exist sends the administrator to change it."""
    with pytest.raises(llm.LlmError) as exc:
        await _ask(lambda r: httpx.Response(400, json={"error": {"message": message}}))
    assert exc.value.code == code
