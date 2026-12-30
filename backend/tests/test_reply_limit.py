"""The longest reply of a model: its own setting, automatic from the context window, and what filled a reply cut by it."""

import json
import uuid

import httpx
import pytest

from app.ai import adapt, engine, llm
from app.ai.providers import ProviderAccess, automatic_reply_limit
from tests.conftest import sign_in
from tests.test_ai import world


@pytest.fixture(autouse=True)
def _forget():
    adapt.forget()
    yield
    adapt.forget()


def _p(kind: str = "mistral", window: int = 1_048_576, limit: int | None = None) -> ProviderAccess:
    return ProviderAccess(uuid.uuid4(), "Model", kind, "m-1", "http://llm.local/v1", None, window, "sk", "low", limit)


async def _ask(p: ProviderAccess, server) -> llm.Reply:  # noqa: ANN001
    return await llm.chat(p, [{"role": "user", "content": "x"}], [], transport=httpx.MockTransport(server))


def test_it_is_a_quarter_of_the_window_up_to_a_maximum_unless_it_is_set():
    assert [automatic_reply_limit(w) for w in (1_048_576, 128_000, 32_000)] == [32_000, 32_000, 8_000]
    assert adapt.reply_limit(_p()) == 32_000 and adapt.reply_limit(_p(limit=50_000)) == 50_000


@pytest.mark.parametrize(("kind", "message", "most"), [
    ("openai", "max_tokens is too large: 32000. This model supports at most 16384 completion tokens.", 16384),
    ("openai", "max_completion_tokens is too large: 32000. This model supports at most 16384 completion tokens.", 16384),
    ("anthropic", "max_tokens: 32000 > 8192, which is the maximum allowed number of output tokens for claude-3-5-haiku", 8192)])
async def test_a_model_that_writes_less_says_its_maximum_and_it_is_remembered(kind, message, most):
    sent = []

    def server(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content)["max_tokens"])
        if sent[-1] > most:
            return httpx.Response(400, json={"error": {"message": message}})
        return httpx.Response(200, json={"content": [{"type": "text", "text": "ok"}],
                                         "choices": [{"message": {"content": "ok"}}]})

    p = _p(kind)
    for _ in range(2):
        assert (await _ask(p, server)).text == "ok"
    assert sent == [32_000, most, most]


def _stream(*deltas: dict, usage: dict) -> httpx.Response:
    chunks = [*({"choices": [{"delta": d}]} for d in deltas),
              {"choices": [{"delta": {}, "finish_reason": "length"}], "usage": usage}]
    return httpx.Response(200, headers={"content-type": "text/event-stream"},
                          text="".join(f"data: {json.dumps(c)}\n\n" for c in chunks))


THINKING = {"content": [{"type": "thinking", "thinking": [{"type": "text", "text": "abcd" * 900}]}]}
CALL = {"tool_calls": [{"index": 0, "id": "a", "function": {"name": "report", "arguments": '{"x": "' + "abcd" * 900}}]}


@pytest.mark.parametrize(("deltas", "usage", "by"), [
    ([THINKING], {"completion_tokens": 1000}, "reasoning"),
    ([{"reasoning_content": "abcd" * 900}], {"completion_tokens": 1000}, "reasoning"),
    ([{"content": "Hm"}], {"completion_tokens": 1000, "completion_tokens_details": {"reasoning_tokens": 990}}, "reasoning"),
    ([CALL], {"completion_tokens": 1000}, "answer"),
    ([{"content": "Hm"}], {"completion_tokens": 1000}, "unknown")])
async def test_what_filled_a_reply_that_was_cut(deltas, usage, by):
    reply = await _ask(_p(), lambda r: _stream(*deltas, usage=usage))
    assert reply.truncated and engine._filled_by(reply) == by


async def test_the_setting_is_saved_with_the_model_and_leaves_room_to_read(client):
    world()
    await sign_in(client, "admin@acme.test")
    body = {"name": "M", "kind": "mistral", "model": "m-1", "endpoint": "http://llm.local/v1", "context_window": 32_000,
            "api_key": "sk-123456789"}
    made = (await client.post("/api/v1/ai/providers", json=body)).json()
    assert made["max_reply_tokens"] is None
    url = f"/api/v1/ai/providers/{made['id']}"
    refused = await client.patch(url, json={**body, "version": made["version"], "max_reply_tokens": 20_000})
    assert refused.status_code == 422 and "reply_limit_too_high" in refused.text
    saved = await client.patch(url, json={**body, "version": made["version"], "max_reply_tokens": 12_000})
    assert saved.status_code == 200 and saved.json()["max_reply_tokens"] == 12_000
