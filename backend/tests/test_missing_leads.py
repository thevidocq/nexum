"""The checker asks what nobody looked for: the model gets its tools back once and decides how to look."""

import json
import uuid

import httpx

from app.ai import engine
from app.investigation import verdict_check
from tests.test_investigation import simulated  # noqa: F401  (fixture)
from tests.test_verdict_check import Checker, _start

LEAD = {"question": "Where did the accepted connection lead?", "why": "Step 2 shows one accepted by 10.0.0.9."}


class Asking(Checker):
    """A checker that finds a lead nobody followed, `asks` times."""

    def __init__(self, asks: int = 1):
        super().__init__(reject=0)
        self.asks, self.turns = asks, []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "llm.local":
            body = json.loads(request.content)
            names = [t["function"]["name"] for t in body.get("tools") or []]
            if names == ["report_check"]:
                self.checks += 1
                args = {"about_main_alarm": True, "unsupported": [], "unexplored": [LEAD] if self.checks <= self.asks else []}
                return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [
                    {"id": "k", "type": "function", "function": {"name": "report_check", "arguments": json.dumps(args)}}]}}]})
            self.turns.append((names, [m.get("content") or "" for m in body["messages"] if m["role"] == "tool"]))
        return await super().handle_async_request(request)


def _told(model: Asking) -> list[tuple[list[str], str]]:
    return [(names, said[-1]) for names, said in model.turns if said and "investigate_further" in said[-1]]


async def _check(client, w) -> dict:
    return (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]["result"]["verdict"]["check"]


async def test_a_lead_gives_the_model_its_tools_back_once(client, simulated):  # noqa: F811
    w, run_id = await _start(client, "warn")
    model = Asking()
    assert await engine.run_analysis(uuid.UUID(run_id), transport=model) == "succeeded"
    [(names, said)] = _told(model)
    assert "query_source" in names and "propose_verdict" in names  # not the verdict alone
    assert LEAD["question"] in said and LEAD["why"] in said
    check = await _check(client, w)
    assert model.checks >= 2 and check["retried"] and "leads" not in check
    assert not any(m["code"] == "unexplored" for m in check["minor"])


async def test_a_lead_that_stays_is_minor_and_is_not_asked_again(client, simulated):  # noqa: F811
    w, run_id = await _start(client, "warn")
    model = Asking(asks=99)
    assert await engine.run_analysis(uuid.UUID(run_id), transport=model) == "succeeded"
    assert len(_told(model)) == 1
    check = await _check(client, w)
    assert check["minor"][0] == {"level": 2, "code": "unexplored", "text": f"{LEAD['question']} {LEAD['why']}"}
    assert not any(i["code"] == "unexplored" for i in check["issues"])


async def test_without_the_correction_the_lead_is_only_shown(client, simulated):  # noqa: F811
    w, run_id = await _start(client, "warn", correct=False)
    model = Asking()
    assert await engine.run_analysis(uuid.UUID(run_id), transport=model) == "succeeded"
    assert _told(model) == [] and model.checks == 1 and (await _check(client, w))["minor"][0]["code"] == "unexplored"


def test_leads_are_read_whatever_the_model_sends():
    assert verdict_check.leads(None) == verdict_check.leads({"unexplored": "none"}) == []
    assert len(verdict_check.leads({"unexplored": [LEAD, "odd", {"question": " "}, LEAD, LEAD, LEAD]})) == 3
