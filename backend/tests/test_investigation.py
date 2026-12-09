"""The investigation agent: function calling against a fake model, queries on the simulated Sentinel, held queries,
the stored trace, the verdict and the data protection of query results."""

import json
import uuid

import httpx
import pytest
from simulator import app as sim_app
from simulator import state

from app.ai import engine
from app.core.config import get_settings
from app.investigation.agent import summarize_rows
from tests.conftest import owner_conn, sign_in
from tests.test_ai import _provider, world


def _fake_agent(body: dict) -> dict:
    """A model that plans, queries the source twice (the second beyond the window limit), checks related alarms,
    then proposes a verdict citing the first query."""
    called = [c["function"]["name"] for m in body["messages"] if m.get("role") == "assistant"
              for c in m.get("tool_calls") or []]
    n = len(called)
    content = None
    if n == 0:
        content = "Plan: check the account's sign-ins, then related alarms."
        name, args = "query_source", {"query": "SigninLogs | summarize count() by ResultType",
                                      "purpose": "Failed and successful sign-ins"}
    elif n == 1:
        name, args = "query_source", {"query": "SigninLogs | take 5", "start": "2020-01-01T00:00:00Z",
                                      "purpose": "Long history"}
    elif n == 2:
        name, args = "related_alarms", {"value": "a.ferri@bancaorizzonte.it"}
    else:
        name, args = "propose_verdict", {
            "outcome": "true_positive_malicious", "confidence": 0.82, "summary": "Account compromise.",
            "evidence": [{"finding": "Failed sign-ins before a success.", "steps": [2, 99]}],
            "source_update": {"comment": "Nexum: compromise confirmed by sign-in logs.", "tags": ["nexum"]}}
    msg = {"role": "assistant", "content": content, "tool_calls": [
        {"id": f"call_{n}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}
    return {"choices": [{"message": msg}], "usage": {"prompt_tokens": 100, "completion_tokens": 20}}


class Fakes(httpx.AsyncBaseTransport):
    """The fake model on llm.local, everything else to the source simulator."""

    def __init__(self):
        self.sim = httpx.ASGITransport(app=sim_app.app)
        self.sent: list[dict] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "llm.local":
            body = json.loads(request.content)
            self.sent.append(body)
            return httpx.Response(200, json=_fake_agent(body))
        return await self.sim.handle_async_request(request)


@pytest.fixture
def simulated(tmp_path, monkeypatch):
    monkeypatch.setattr(state, "STATE_FILE", tmp_path / "state.json")
    state.stop()
    state.start("mssp-demo")
    monkeypatch.setenv("NEXUM_SIMULATOR_ENABLED", "true")
    get_settings.cache_clear()
    yield
    state.stop()
    get_settings.cache_clear()


async def test_investigation_end_to_end(client, simulated):
    w = world()
    with owner_conn() as c:
        c.execute("UPDATE connectors SET simulated = true, config = config || '{\"workspace_name\": \"bo-sentinel\"}' "
                  "WHERE id = %s", (w["k"],))
    await sign_in(client, "admin@acme.test")
    pid = await _provider(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    r = await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "mode": {"mode": "llm"}, "provider": {"provider_id": pid},
        "queries": {"allowed_tables": [], "max_window_hours": 72, "max_rows": 1000, "max_queries": 10}}})
    assert r.status_code == 200, r.text

    started = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")
    assert started.status_code == 201 and started.json()["status"] == "queued"
    fakes = Fakes()
    assert await engine.run_analysis(uuid.UUID(started.json()["id"]), transport=fakes) == "succeeded"

    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    steps = inv["steps"]
    assert [(s["seq"], s["kind"], s["status"]) for s in steps] == [
        (1, "plan", "ok"), (2, "query", "ok"), (3, "query", "held"), (4, "related", "ok"), (5, "verdict", "ok")]
    q = steps[1]["data"]
    assert q["tables"] == ["SigninLogs"] and q["columns"] == ["ResultType", "count_"] and q["row_count"] > 0
    assert steps[2]["data"]["reason"] == "window_too_long" and "sample" not in steps[2]["data"]
    verdict = inv["result"]["verdict"]
    assert verdict["outcome"] == "true_positive_malicious" and verdict["confidence"] == 0.82
    assert verdict["evidence"][0]["steps"] == [2]  # a step that does not exist is dropped
    assert verdict["source_update"]["comment"].startswith("Nexum:") and not verdict["needs_analyst"]
    assert inv["result"]["queries"] == 1 and inv["result"]["held"] == 1

    # The model sees the source's language and limits, and only the most frequent values (raw logs off).
    assert "KQL" in fakes.sent[0]["messages"][0]["content"] and "72 hours" in fakes.sent[0]["messages"][0]["content"]
    tool_results = [m for m in fakes.sent[-1]["messages"] if m["role"] == "tool"]
    first = json.loads(tool_results[0]["content"])
    assert first["step"] == 2 and "top_values" in first and "rows" not in first

    # Investigations stay out of the analyses list; the verdict is in the journal; the query is audited.
    assert (await client.get(f"/api/v1/alarms/{w['alarm']}/ai-runs")).json() == []
    journal = (await client.get(f"/api/v1/alarms/{w['alarm']}/journal")).json()
    assert journal[0]["details"]["event"] == "ai_investigation"
    with owner_conn() as c:
        audited = c.execute("SELECT actor_type, actor_label FROM audit_log WHERE action = 'source.query.run'").fetchall()
    assert audited == [("system", "AI investigation")]


def test_summarize_rows_keeps_frequent_values_only():
    out = summarize_rows(["user", "ip"], [["a", "1"], ["a", "2"], ["b", "1"]])
    assert out == {"user": [["a", 2], ["b", 1]], "ip": [["1", 2], ["2", 1]]}
