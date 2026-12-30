"""Mistral as a provider: the requests keep its rules, its replies in parts are read, and a whole investigation runs."""

import json
import re
import uuid

import httpx
import pytest

from app.ai import adapt, engine, llm
from app.ai.providers import ProviderAccess
from tests.conftest import owner_conn
from tests.test_investigation import simulated  # noqa: F401  (fixture)
from tests.test_llm_stream import sse
from tests.test_verdict_check import Checker, _start

TOOL = {"name": "report", "description": "d", "parameters": {"type": "object", "properties": {"ok": {"type": "boolean"}}}}


@pytest.fixture(autouse=True)
def _forget():
    adapt.forget()
    yield
    adapt.forget()


def _p(endpoint: str | None = None) -> ProviderAccess:
    return ProviderAccess(uuid.uuid4(), "Mistral", "mistral", "mistral-large-latest", endpoint, None, 128_000, "sk")


def against_the_rules(body: dict) -> str | None:
    """What Mistral refuses in a request."""
    if "stream_options" in body:
        return "stream_options: extra inputs are not permitted"
    before = None
    for m in body["messages"]:
        if m["role"] == "user" and before == "tool":
            return "Unexpected role 'user' after role 'tool'"
        if m["role"] == "assistant" and not m.get("content") and not m.get("tool_calls"):
            return "Assistant message must have either content or tool_calls, but not none."
        ids = [c["id"] for c in m.get("tool_calls") or []] + ([m["tool_call_id"]] if m["role"] == "tool" else [])
        if not all(re.fullmatch(r"[a-zA-Z0-9]{9}", i) for i in ids):
            return "Tool call id has to be defined, only a-z, A-Z, 0-9, with a length of 9."
        before = m["role"]
    return None


async def test_a_conversation_keeps_mistrals_rules():
    seen = {}

    def server(request: httpx.Request) -> httpx.Response:
        seen.update(url=str(request.url), key=request.headers["authorization"], body=json.loads(request.content))
        assert against_the_rules(seen["body"]) is None
        return sse([{"choices": [{"index": 0, "delta": {"content": [{"type": "thinking", "thinking": [
                        {"type": "text", "text": "Hidden."}]}]}}]},
                    {"choices": [{"index": 0, "delta": {"content": [{"type": "text", "text": "Seen."}]}}]},
                    {"choices": [{"index": 0, "delta": {"content": "", "tool_calls": [
                        {"index": 0, "id": "aB3dE6gH9", "function": {"name": "report", "arguments": "{\"ok\": true}"}}]},
                        "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 90, "completion_tokens": 7}},
                    "[DONE]"])
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "go"}, {"role": "assistant", "content": ""},
                {"role": "assistant", "content": None, "tool_calls": [{"id": "call_long_id", "name": "report", "arguments": {}}]},
                {"role": "tool", "tool_call_id": "call_long_id", "name": "report", "content": "{}"},
                {"role": "user", "content": "The knowledge arrived."}]
    reply = await llm.chat(_p(), messages, [TOOL], force="report", transport=httpx.MockTransport(server))
    assert seen["url"] == "https://api.mistral.ai/v1/chat/completions" and seen["key"] == "Bearer sk"
    sent = seen["body"]["messages"]
    assert sent[2]["tool_calls"][0]["id"] == sent[3]["tool_call_id"] and "The knowledge arrived." in sent[3]["content"]
    assert messages[-1]["role"] == "user"  # the conversation itself is unchanged
    assert reply.text == "Seen." and reply.tool_calls[0]["arguments"] == {"ok": True}
    assert (reply.input_tokens, reply.output_tokens) == (90, 7)


async def test_the_list_shows_the_models_that_can_be_used_with_their_window():
    def server(request: httpx.Request) -> httpx.Response:
        yes = {"completion_chat": True, "function_calling": True}
        return httpx.Response(200, json={"data": [
            {"id": "mistral-large-latest", "max_context_length": 256000, "capabilities": yes},
            {"id": "mistral-embed", "max_context_length": 8192, "capabilities": {**yes, "completion_chat": False}},
            {"id": "mistral-5-nano", "capabilities": {**yes, "function_calling": False}}]})  # a preview, not up to date
    found = await llm.list_models("mistral", None, "sk", transport=httpx.MockTransport(server))
    assert [(m.id, m.context_window) for m in found] == [("mistral-large-latest", 256000), ("mistral-5-nano", None)]


async def test_a_setting_refused_with_422_is_left_out():
    def server(request: httpx.Request) -> httpx.Response:
        if "reasoning_effort" in json.loads(request.content):
            return httpx.Response(422, json={"detail": [{"loc": ["body", "reasoning_effort"], "msg": "not supported"}]})
        return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}], "usage": {}})
    p = _p()
    p.reasoning = "low"
    assert (await llm.chat(p, [{"role": "user", "content": "x"}], [], transport=httpx.MockTransport(server))).text == "OK"


def _flash(message_of_the_levels: str = "reasoning_effort: supported values are low, high, max"):
    """Mistral 5 Flash: the temperature is refused naming the reasoning; it takes low, high and max, high when none is given."""
    asked: list[dict] = []

    def server(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        asked.append(body)
        why = None
        if body.get("temperature", 1.0) != 1.0:
            why = "temperature is controlled by reasoning_effort for this model; omit it or use 1.0."
        elif body.get("reasoning_effort", "high") not in ("low", "high", "max"):
            why = message_of_the_levels
        if why:
            return httpx.Response(400, json={"object": "error", "message": why, "type": "invalid_request", "code": 3051})
        return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}], "usage": {}})
    return asked, httpx.MockTransport(server)


@pytest.mark.parametrize(("chosen", "used"), [("low", "low"), ("high", "high"), ("medium", "low"), ("off", "low"),
                                              ("default", None)])
@pytest.mark.parametrize("said", ["reasoning_effort: supported values are low, high, max", "invalid reasoning_effort"])
async def test_the_level_of_reasoning_stays_or_becomes_the_nearest(chosen, used, said):
    asked, transport = _flash(said)
    p = _p()
    p.reasoning = chosen
    for _ in range(2):
        assert (await llm.chat(p, [{"role": "user", "content": "x"}], [], transport=transport)).text == "OK"
        assert asked[-1].get("reasoning_effort") == used and "temperature" not in asked[-1]
    refusals = 1 + (chosen in ("medium", "off"))
    assert len(asked) == refusals + 2  # learned the first time


async def test_two_levels_of_one_model_do_not_mix():
    asked, transport = _flash()
    low, medium = _p(), _p()
    low.reasoning, medium.reasoning = "high", "medium"
    for p, used in ((medium, "low"), (low, "high"), (medium, "low")):
        await llm.chat(p, [{"role": "user", "content": "x"}], [], transport=transport)
        assert asked[-1]["reasoning_effort"] == used


class Mistral(Checker):
    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "llm.local" and (why := against_the_rules(json.loads(request.content))):
            return httpx.Response(400, json={"object": "error", "message": why, "code": 3230})
        return await super().handle_async_request(request)


async def test_a_whole_investigation_with_mistral(client, simulated, monkeypatch):  # noqa: F811
    monkeypatch.setattr(engine, "RETRY_AFTER_S", 0)
    w, run_id = await _start(client, "warn")
    with owner_conn() as c:
        c.execute("UPDATE llm_providers SET kind = 'mistral'")
    assert await engine.run_analysis(uuid.UUID(run_id), transport=Mistral(reject=1)) == "succeeded"
    verdict = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]["result"]["verdict"]
    assert verdict["outcome"] and verdict["source_update"]["comment"] and verdict["check"]["judge"] == "ok"
