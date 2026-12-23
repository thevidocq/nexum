"""Models that refuse settings others take: the request is adapted, remembered, and the investigation goes on."""

import json
import uuid

import httpx
import pytest

from app.ai import adapt, engine, llm
from app.ai.providers import ProviderAccess
from tests.test_investigation import simulated  # noqa: F401  (fixture)
from tests.test_verdict_check import Checker, _start

TOOL = {"name": "report", "description": "d", "parameters": {"type": "object", "properties": {"ok": {"type": "boolean"}}}}


@pytest.fixture(autouse=True)
def _forget():
    adapt.forget()
    yield
    adapt.forget()


def _no(message: str) -> httpx.Response:
    return httpx.Response(400, json={"type": "error", "error": {"type": "invalid_request_error", "message": message}})


class Sonnet:
    """The rules of Claude Sonnet 5.6: no temperature, no forced tool, reasoning bound to what comes before it."""

    def __init__(self, answers_in_words: int = 0):
        self.sent: list[dict] = []
        self.words, self.accepted = answers_in_words, 0

    @staticmethod
    def _before(body: dict, upto: int) -> str:
        # A text and one block of text are the same message; the cache breakpoint is not part of it.
        messages = [[m["role"], [{"type": "text", "text": m["content"]}] if isinstance(m["content"], str) else m["content"]]
                    for m in body["messages"][:upto]]
        plain = json.dumps([body.get("system"), body.get("tools"), messages])
        return str(hash(plain.replace(', "cache_control": {"type": "ephemeral"}', "")))

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.sent.append(body)
        if "temperature" in body:
            return _no("`temperature` is not supported for this model.")
        if body.get("tool_choice", {}).get("type") in ("tool", "any"):
            return _no('tool_choice: type "tool" and "any" are not supported for this model.')
        for i, m in enumerate(body["messages"]):
            for b in m["content"] if isinstance(m["content"], list) else []:
                if b["type"] == "thinking" and b["signature"] != self._before(body, i):
                    return _no(f"messages.{i}.content.0: Invalid `signature` in `thinking` block. The block is bound to a "
                               "different conversation. Remove the block.")
        self.accepted += 1
        content = [{"type": "thinking", "thinking": "", "signature": self._before(body, len(body["messages"]))}]
        content.append({"type": "text", "text": "Fine."} if self.accepted <= self.words else
                       {"type": "tool_use", "id": f"t{self.accepted}", "name": "report", "input": {"ok": True}})
        return httpx.Response(200, json={"content": content, "stop_reason": "end_turn",
                                         "usage": {"input_tokens": 100, "output_tokens": 10}})


def _p(kind: str = "anthropic", reasoning: str = "default") -> ProviderAccess:
    return ProviderAccess(uuid.uuid4(), "Claude", kind, "claude-sonnet-5-6", None, None, 1_000_000, "sk", reasoning)


async def test_a_model_that_refuses_settings_is_asked_without_them_and_remembered():
    server = Sonnet()
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "check"}]
    for _ in range(2):
        reply = await llm.chat(_p(), messages, [TOOL], force="report", max_tokens=1500, transport=httpx.MockTransport(server))
        assert reply.tool_calls[0]["arguments"] == {"ok": True}
    assert len(server.sent) == 4  # two refusals the first time, none the second
    last = server.sent[-1]
    assert "temperature" not in last and "tool_choice" not in last and last["max_tokens"] == 1500 + adapt.REASONING_TOKENS


async def test_a_tool_that_cannot_be_forced_is_asked_for_in_words():
    server = Sonnet(answers_in_words=1)
    reply = await llm.chat(_p(), [{"role": "user", "content": "check"}], [TOOL], force="report",
                           transport=httpx.MockTransport(server))
    assert reply.tool_calls and "Call report now" in json.dumps(server.sent[-1]["messages"][-1])
    assert reply.input_tokens == 200  # both turns are counted


async def test_the_reasoning_goes_back_unchanged_or_is_left_out_when_the_conversation_changed():
    server = Sonnet()
    transport = httpx.MockTransport(server)
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "check"}]

    async def turn(tools):
        reply = await llm.chat(_p(), messages, tools, transport=transport)
        messages.append(reply.message())
        messages.append({"role": "tool", "tool_call_id": reply.tool_calls[0]["id"], "name": "report", "content": "{}"})
    await turn([TOOL])
    await turn([TOOL])
    assert server.accepted == 2 and server.sent[-1]["messages"][1]["content"][0]["type"] == "thinking"
    other = {**TOOL, "name": "report", "description": "another"}  # the tools change, as on the verdict's turns
    await turn([other])
    assert server.accepted == 3
    assert [b["type"] for b in server.sent[-1]["messages"][1]["content"]] == ["tool_use"]  # the call stays
    await turn([other])
    assert server.accepted == 4 and len(server.sent) == 6  # one refusal (temperature), one (reasoning): no more


async def test_a_refusal_that_names_nothing_we_can_leave_out_is_an_error():
    calls = []
    def server(request):
        calls.append(1)
        return _no("messages: too long")
    with pytest.raises(llm.LlmError):
        await llm.chat(_p(), [{"role": "user", "content": "x"}], [], transport=httpx.MockTransport(server))
    assert len(calls) == 1


async def test_the_reasoning_setting_reaches_anthropic():
    server = Sonnet()
    await llm.chat(_p(reasoning="off"), [{"role": "user", "content": "x"}], [TOOL], transport=httpx.MockTransport(server))
    assert server.sent[-1]["output_config"] == {"effort": "low"}


class Reasoning(Checker):
    """The rules of an OpenAI reasoning model, for a whole investigation."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "llm.local":
            body = json.loads(request.content)
            if "max_tokens" in body:
                return _no("Unsupported parameter: 'max_tokens'. Use 'max_completion_tokens' instead.")
            if "temperature" in body:
                return _no("Unsupported value: 'temperature' does not support 0.1 with this model.")
            if isinstance(body.get("tool_choice"), dict):
                return _no("tool_choice is not supported.")
        return await super().handle_async_request(request)


async def test_a_whole_investigation_and_its_check_with_such_a_model(client, simulated, monkeypatch):  # noqa: F811
    monkeypatch.setattr(engine, "RETRY_AFTER_S", 0)
    w, run_id = await _start(client, "warn")
    assert await engine.run_analysis(uuid.UUID(run_id), transport=Reasoning(reject=0)) == "succeeded"
    verdict = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]["result"]["verdict"]
    assert verdict["outcome"] and verdict["check"]["judge"] == "ok"
