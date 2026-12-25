"""The guidance follows the investigation: asked for by the agent when another threat emerges, or given with a verdict on a
threat it was not guided for."""

import json
import uuid

import httpx

from app.ai import engine
from tests.test_investigation import simulated  # noqa: F401  (fixture)
from tests.test_investigation_stages import Model, _setup

RANSOMWARE = "shadow copies or backups deleted"


class Follows(Model):
    """Asks for the guidance of ransomware before its verdict (`asks`), or only gives the verdict about it."""

    def __init__(self, asks: bool, category: str = "ransomware_impact"):
        super().__init__(category)
        self.asks, self.told = asks, []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        got = await super().handle_async_request(request)
        if request.url.host != "llm.local":
            return got
        body, data = json.loads(request.content), got.json()
        call = data["choices"][0]["message"]["tool_calls"][0]["function"]
        now = [m["content"] for m in body["messages"] if m["role"] == "tool"]
        self.told += [t for t in now if t not in self.told]
        offered = [t["function"]["name"] for t in body.get("tools") or []]
        if self.asks and call["name"] == "propose_verdict" and "threat_guidance" in offered:
            asked = sum("guidance" in t or "already have" in t for t in self.told)
            if asked < 2:  # the second time, the same one again
                call.update(name="threat_guidance", arguments=json.dumps(
                    {"category": "ransomware_impact", "reason": "Shadow copies deleted (step 3)."}))
        return httpx.Response(200, json=data)


async def _investigate(client, model) -> tuple[dict, list[dict]]:
    w = await _setup(client)
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    assert await engine.run_analysis(uuid.UUID(run_id), transport=model) == "succeeded"
    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    return inv, [s["data"] for s in inv["steps"] if s["kind"] == "plan" and s["data"].get("guidance")]


async def test_the_agent_asks_for_the_guidance_of_the_threat_it_finds(client, simulated):  # noqa: F811
    model = Follows(asks=True)
    inv, given = await _investigate(client, model)
    first = next(m["content"] for m in model.sent[1]["messages"] if "Guidance for this category" in str(m["content"]))
    assert "forwarding rule" in first and RANSOMWARE not in first  # the classification's, identity and access
    assert sum(RANSOMWARE in t for t in model.told) == 1 and any("already have its guidance" in t for t in model.told)
    assert not any("another_threat" in t for t in model.told)  # it had it: the verdict is not sent back for it
    assert [(d["guidance"], d["text"]) for d in given] == [("ransomware_impact", "Shadow copies deleted (step 3).")]
    assert inv["result"]["verdict"]["category"] == "ransomware_impact"


async def test_a_verdict_on_another_threat_gets_its_guidance_first(client, simulated):  # noqa: F811
    model = Follows(asks=False)
    inv, given = await _investigate(client, model)
    back = [json.loads(t) for t in model.told if "another_threat" in t]
    assert len(back) == 1 and RANSOMWARE in back[0]["guidance"]  # once
    assert [d["guidance"] for d in given] == ["ransomware_impact"]
    assert inv["result"]["verdict"]["reclassification_reason"]


async def test_the_same_threat_or_a_general_one_goes_straight_on(client, simulated):  # noqa: F811
    model = Follows(asks=False, category="identity_access")
    _, given = await _investigate(client, model)
    assert given == [] and not any("another_threat" in t for t in model.told)
