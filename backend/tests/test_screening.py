"""Source schema (read, stored, given to the agent), the screening before the agent reasons, the refusal of
tables the source does not have, and automatic investigations."""

import json
import uuid

from connectors.sentinel.screening import queries as screening

from app.ai import engine
from app.ai.runs import queue_automatic
from app.core.db import session_scope
from app.investigation import schema as source_schema
from tests.conftest import owner_conn, sign_in
from tests.test_ai import _provider, world
from tests.test_investigation import Fakes, _triage, simulated  # noqa: F401  (fixture)


def test_screening_queries_quote_values_and_cover_entities():
    out = screening([("account", 'a.ferri@x.it'), ("host", "BO-WS-0114.corp.local"), ("ip", "1.2.3.4"),
                     ("account", 'CORP\\evil"user')])
    assert out[0].key == "account_signins" and out[0].subject == "a.ferri@x.it" and out[0].pack == "account_activity"
    assert {x.pack for x in screening([("host", "h1")], ["host_files"])} == {"host_files"}
    assert any(x.subject == "BO-WS-0114" for x in out)
    q = next(x.query for x in out if "evil" in x.subject)
    assert 'AccountName =~ "evil\\"user"' in q  # quoted, domain removed
    assert all(x.tables for x in out)


class Model(Fakes):
    """The fake model: describe a table, then a query on a table the workspace lacks, then a verdict."""

    def __init__(self):
        super().__init__()

    async def handle_async_request(self, request):
        import httpx
        if request.url.host != "llm.local":
            return await self.sim.handle_async_request(request)
        body = json.loads(request.content)
        if triage := _triage(body):
            return triage
        self.sent.append(body)
        n = sum(len(m.get("tool_calls") or []) for m in body["messages"] if m.get("role") == "assistant")
        name, args = [("describe_table", {"table": "SigninLogs"}),
                      ("query_source", {"query": "Firewall_CL | take 5", "purpose": "Firewall"}),
                      ("propose_verdict", {"outcome": "benign", "confidence": 0.7, "summary": "ok", "evidence": [],
                                           "source_update": {"comment": "c"}})][min(n, 2)]
        msg = {"role": "assistant", "content": None, "tool_calls": [
            {"id": f"c{n}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}
        return httpx.Response(200, json={"choices": [{"message": msg}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}})


async def _setup(client) -> dict:
    w = world()
    with owner_conn() as c:
        c.execute("UPDATE connectors SET simulated = true, config = config || '{\"workspace_name\": \"bo-sentinel\"}' "
                  "WHERE id = %s", (w["k"],))
    await sign_in(client, "admin@acme.test")
    pid = await _provider(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "provider": {"provider_id": pid}, "mode": {"mode": "llm"}}})
    return w


async def test_schema_screening_and_unknown_tables(client, simulated):  # noqa: F811
    w = await _setup(client)
    assert await source_schema.refresh(w["k"], transport=Fakes().sim) == "ok"
    async with session_scope("tenant", w["tid"]) as db:
        stored = await source_schema.stored(db, w["k"])
    by_name = {t["name"]: t for t in stored.tables}
    assert by_name["SigninLogs"]["has_data"] and not by_name["Syslog"]["has_data"]
    assert ["UserPrincipalName", "string"] in by_name["SigninLogs"]["columns"]

    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    fakes = Model()
    assert await engine.run_analysis(uuid.UUID(run_id), transport=fakes) == "succeeded"
    steps = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]["steps"]
    screened = [s for s in steps if s["kind"] == "query" and s["data"]["screening"]]
    assert screened[0]["data"]["screening"] == {"key": "account_signins", "subject": "a.ferri@bancaorizzonte.it"}
    assert screened and all(s["status"] == "ok" for s in screened)
    assert steps[0]["kind"] == "triage" and steps[0]["data"]["screening"] == ["account_activity"]
    assert screened[0]["seq"] == 2 and screened[0]["data"]["purpose"].startswith("Sign-ins of a.ferri")
    # Only the pack the triage chose: no mailbox or host queries.
    assert {s["data"]["screening"]["key"] for s in screened} <= {"account_signins", "account_logons"}
    refused = next(s for s in steps if s["kind"] == "query" and not s["data"]["screening"])
    assert refused["status"] == "refused" and refused["data"]["reason"] == "table_not_in_source"

    first = fakes.sent[0]["messages"]
    assert "SigninLogs" in first[0]["content"] and "Syslog" not in first[0]["content"]  # tables with data only
    assert "Screening run on the source" in first[-1]["content"] and "First-stage classification" in first[-2]["content"]
    described = json.loads([m for m in fakes.sent[1]["messages"] if m["role"] == "tool"][0]["content"])
    assert {"name": "IPAddress", "type": "string"} in described["columns"]


async def test_automatic_investigation_for_new_alarms(client, simulated):  # noqa: F811
    w = await _setup(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    r = await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "automatic": {"enabled": True, "min_severity": "high", "max_iterations": 6, "kind": "investigation"}}})
    assert r.status_code == 200, r.text
    async with session_scope("platform") as db:
        out = await queue_automatic(db)
    assert out["queued"] >= 1
    with owner_conn() as c:
        kinds = c.execute("SELECT kind, trigger FROM ai_runs WHERE alarm_id = %s", (w["alarm"],)).fetchall()
    assert kinds == [("investigation", "automatic")]
