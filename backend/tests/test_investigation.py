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
from app.investigation import agent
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
            "evidence": [{"finding": "Failed sign-ins before a success.", "steps": [3, 99]}],
            "questions": [{"question": "Did the sign-in succeed?", "status": "confirmed", "answer": "Yes.", "steps": [3]}],
            "category": "identity_access",
            "severity": {"value": "critical", "reason": "Privileged account."},
            "events": [
                {"title": "Failed sign-ins, then a success", "time": "2026-01-10T08:01:00Z", "status": "confirmed",
                 "entities": ["a.ferri", "a.ferri"], "tactic": "initial_access", "steps": [3]},
                {"title": "Long history query", "time": "2026-01-10T07:00:00Z", "status": "confirmed",
                 "tactic": "made_up", "steps": [4]},
                {"title": "Made up", "status": "confirmed", "steps": [99]},
                {"title": "Company VPN", "time": "2026-01-10T08:00:00Z", "status": "ruled_out", "steps": [3]}],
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
            if triage := _triage(body):
                return triage
            self.sent.append(body)
            return httpx.Response(200, json=_fake_agent(body))
        return await self.sim.handle_async_request(request)


def _triage(body: dict) -> httpx.Response | None:
    """The fixed stages: the model classifies the alarm (the only tool offered is classify_alarm), and the checker
    finds the verdict sound (report_check)."""
    tools = [t["function"]["name"] for t in body.get("tools") or []]
    if tools == ["report_check"]:
        msg = {"role": "assistant", "content": None, "tool_calls": [{"id": "c0", "type": "function", "function": {
            "name": "report_check", "arguments": json.dumps({"about_main_alarm": True, "unsupported": []})}}]}
        return httpx.Response(200, json={"choices": [{"message": msg}],
                                         "usage": {"prompt_tokens": 50, "completion_tokens": 10}})
    if tools != ["classify_alarm"]:
        return None
    args = {"category": "identity_access", "hypothesis": "Account takeover.",
            "questions": ["Did the sign-in succeed?"], "screening": ["account_activity"]}
    msg = {"role": "assistant", "content": None, "tool_calls": [{"id": "t0", "type": "function", "function": {
        "name": "classify_alarm", "arguments": json.dumps(args)}}]}
    return httpx.Response(200, json={"choices": [{"message": msg}], "usage": {"prompt_tokens": 50, "completion_tokens": 10}})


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
        "provider": {"provider_id": pid},
        "queries": {"allowed_tables": [], "max_window_hours": 72, "max_rows": 1000, "max_queries": 10,
                    "screening": False}}})
    assert r.status_code == 200, r.text

    started = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")
    assert started.status_code == 201 and started.json()["status"] == "queued"
    fakes = Fakes()
    assert await engine.run_analysis(uuid.UUID(started.json()["id"]), transport=fakes) == "succeeded"

    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    steps = inv["steps"]
    assert [(s["seq"], s["kind"], s["status"]) for s in steps] == [
        (1, "triage", "ok"), (2, "plan", "ok"), (3, "query", "ok"), (4, "query", "held"), (5, "related", "ok"),
        (6, "verdict", "ok")]
    assert (inv["provider_name"], inv["model"]) == ("Local vLLM", "qwen")  # the model that answered, shown with it
    assert steps[0]["data"]["category"] == "identity_access" and steps[0]["data"]["classified"]
    q = steps[2]["data"]
    assert q["tables"] == ["SigninLogs"] and q["columns"] == ["ResultType", "count_"] and q["row_count"] > 0
    assert steps[3]["data"]["reason"] == "window_too_long" and "sample" not in steps[3]["data"]
    verdict = inv["result"]["verdict"]
    assert verdict["outcome"] == "true_positive_malicious" and verdict["confidence"] == 0.82
    assert verdict["evidence"][0]["steps"] == [3]  # a step that does not exist is dropped
    # Attack graph: events cite steps; confirmed needs data (the held query has none); time order, ruled out last.
    assert [(e["title"], e["status"], e["at"], e["tactic"]) for e in verdict["events"]] == [
        ("Long history query", "suspected", "2026-01-10T07:00:00+00:00", None),
        ("Failed sign-ins, then a success", "confirmed", "2026-01-10T08:01:00+00:00", "initial_access"),
        ("Company VPN", "ruled_out", None, None)]
    assert verdict["events"][1]["entities"] == ["a.ferri"]
    alarm_severity = (await client.get(f"/api/v1/alarms/{w['alarm']}")).json()["severity"]
    assert verdict["severity"]["to"] == "critical" and verdict["severity"]["from"] == alarm_severity
    assert verdict["severity"]["change"] == ("confirmed" if alarm_severity == "critical" else "raised")
    assert "severity" not in steps[0]["data"]  # the classification no longer proposes one
    assert verdict["source_update"]["comment"].startswith("Nexum:") and not verdict["needs_analyst"]
    assert inv["result"]["queries"] == 1 and inv["result"]["held"] == 1

    # The model sees the source's language and limits, and only the most frequent values (raw logs off).
    assert "KQL" in fakes.sent[0]["messages"][0]["content"] and "72 hours" in fakes.sent[0]["messages"][0]["content"]
    tool_results = [m for m in fakes.sent[-1]["messages"] if m["role"] == "tool"]
    first = json.loads(tool_results[0]["content"])
    assert first["step"] == 3 and "top_values" in first and "rows" not in first

    # The verdict is in the journal; the query is audited.
    journal = (await client.get(f"/api/v1/alarms/{w['alarm']}/journal")).json()
    assert journal[0]["details"]["event"] == "ai_investigation"
    with owner_conn() as c:
        audited = c.execute("SELECT actor_type, actor_label FROM audit_log WHERE action = 'source.query.run'").fetchall()
    assert audited == [("system", "AI investigation")]


def test_summarize_rows_keeps_frequent_values_only():
    out = summarize_rows(["user", "ip"], [["a", "1"], ["a", "2"], ["b", "1"]])
    assert out == {"user": [["a", 2], ["b", 1]], "ip": [["1", 2], ["2", 1]]}


async def test_review_held_query_follow_up_and_decision(client, simulated):
    w = world()
    with owner_conn() as c:
        c.execute("UPDATE connectors SET simulated = true, config = config || '{\"workspace_name\": \"bo-sentinel\"}' "
                  "WHERE id = %s", (w["k"],))
    await sign_in(client, "admin@acme.test")
    pid = await _provider(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "provider": {"provider_id": pid},
        "queries": {"allowed_tables": [], "max_window_hours": 72, "max_rows": 1000, "max_queries": 10,
                    "screening": False}}})
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    assert (await client.get("/api/v1/review/counts")).json()["running"] == 1
    from app.investigation import review
    fakes = Fakes()
    review_transport = fakes  # the held query, run by the analyst, goes to the simulator too
    assert await engine.run_analysis(uuid.UUID(run_id), transport=fakes) == "succeeded"

    counts = (await client.get("/api/v1/review/counts")).json()
    assert counts["awaiting"] == 1 and counts["running"] == 0
    item = (await client.get("/api/v1/review?view=awaiting")).json()[0]
    assert item["alarm_id"] == str(w["alarm"]) and item["investigation"]["review_state"] == "awaiting"
    assert item["triage"]["category"] == "identity_access"

    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    held = inv["steps"][3]
    assert held["status"] == "held"
    # The analyst runs the held query, edited (the service is called with the simulator's transport).
    from app.core.db import session_scope
    from app.services.context import Actor
    async with session_scope("tenant", w["tid"]) as db:
        actor = Actor(user_id=None, tenant_id=w["tid"], role="tenant_admin", label="admin@acme.test",
                      all_organizations=True)
        step = await review.run_held(db, actor, w["alarm"], uuid.UUID(run_id), 4, held["version"],
                                     "SigninLogs | take 2", transport=review_transport)
        await db.commit()
    assert step.status == "ok" and step.data["edited"] and step.data["row_count"] == 2
    assert step.data["held_reason"] == "window_too_long" and step.data["approved_by"] == "admin@acme.test"
    again = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations/{run_id}/steps/4/dismiss",
                              json={"version": held["version"]})
    assert again.status_code == 409

    # Approve with an edited comment; a second decision with the old version conflicts.
    ok = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations/{run_id}/approve",
                           json={"version": inv["version"], "comment": "Compromise confirmed. Reset done."})
    assert ok.status_code == 204, ok.text
    late = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations/{run_id}/reject",
                             json={"version": inv["version"], "reason": "no"})
    assert late.status_code == 409
    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    assert inv["review_state"] == "approved" and inv["approved_update"]["edited"] is True
    assert "tags" not in inv["approved_update"]  # the AI proposes no labels for the source
    assert (await client.get("/api/v1/review/counts")).json()["approved_today"] == 1

    # A follow-up: a new run that starts with the analyst's request and sees the investigation so far.
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations", json={"request": "Other hosts of a.ferri?"})
    assert r.status_code == 201
    fakes2 = Fakes()
    assert await engine.run_analysis(uuid.UUID(r.json()["id"]), transport=fakes2) == "succeeded"
    latest = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    assert latest["question"] == "Other hosts of a.ferri?" and latest["steps"][0]["kind"] == "request"
    # One investigation: the follow-up belongs to it and numbers its steps after those before it.
    first = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[1]
    assert latest["investigation_id"] == first["investigation_id"] == run_id
    assert latest["steps"][0]["seq"] == max(x["seq"] for x in first["steps"]) + 1
    # The analyst's request joins the questions to answer; left unanswered, it sends the alarm to an analyst.
    qs = latest["result"]["verdict"]["questions"]
    assert [(q["source"], q["status"]) for q in qs] == [("classification", "confirmed"), ("analyst", "unverified")]
    assert qs[1]["question"] == "Other hosts of a.ferri?" and qs[1]["by"] == "admin"
    assert latest["review_state"] == "needs_analyst"
    first_user = [m for m in fakes2.sent[0]["messages"] if m["role"] == "user"][-1]["content"]
    assert "Other hosts of a.ferri?" in first_user and "SigninLogs | take 2" in first_user
    stale = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations/{run_id}/reject",
                              json={"version": inv["version"], "reason": "x"})
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "investigation_superseded"
    with owner_conn() as c:
        actions = [a for (a,) in c.execute("SELECT action FROM audit_log WHERE action LIKE 'investigation.%%' "
                                           "OR action = 'source.query.run' ORDER BY id").fetchall()]
    assert actions == ["source.query.run", "source.query.run", "investigation.verdict.approved", "source.query.run"]


async def test_a_rejected_verdict_is_investigated_again_with_the_reason(client, simulated):
    """Rejecting with *investigate again*: a new investigation starts; the reason is a claim to verify."""
    w = world()
    with owner_conn() as c:
        c.execute("UPDATE connectors SET simulated = true, config = config || '{\"workspace_name\": \"bo-sentinel\"}' "
                  "WHERE id = %s", (w["k"],))
    await sign_in(client, "admin@acme.test")
    pid = await _provider(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {"provider": {"provider_id": pid}}})
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    assert await engine.run_analysis(uuid.UUID(run_id), transport=Fakes()) == "succeeded"
    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    reason = "185.220.101.4 is the hospital's VPN egress: a.ferri was working remotely."
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations/{run_id}/reject",
                          json={"version": inv["version"], "reason": reason, "investigate_again": True})
    assert r.status_code == 204, r.text
    runs = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()
    assert [x["review_state"] for x in runs[1:]] == ["rejected"] and runs[1]["review_reason"] == reason
    assert runs[0]["status"] == "queued" and runs[0]["question"] == reason
    fakes = Fakes()
    assert await engine.run_analysis(uuid.UUID(runs[0]["id"]), transport=fakes) == "succeeded"
    latest = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    assert latest["steps"][0]["kind"] == "request" and latest["steps"][0]["data"]["rejection"] is True
    asked = [m for m in fakes.sent[0]["messages"] if m["role"] == "user"][-1]["content"]
    assert "rejected the last verdict" in asked and "claim to verify" in asked and reason in asked
    with owner_conn() as c:
        changes = c.execute("SELECT changes FROM audit_log WHERE action = 'investigation.verdict.rejected'").fetchone()[0]
    assert changes["investigate_again"] is True and changes["reason"] == reason
    # Rejected without it: no new run; a follow-up written by the analyst is not a rejection.
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations/{latest['id']}/reject",
                          json={"version": latest["version"], "reason": "Still wrong."})
    assert r.status_code == 204
    assert len((await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()) == 2


async def test_starting_again_begins_a_new_investigation(client, simulated):
    """A new investigation does not see the earlier one; its follow-ups see only it."""
    w = world()
    with owner_conn() as c:
        c.execute("UPDATE connectors SET simulated = true, config = config || '{\"workspace_name\": \"bo-sentinel\"}' "
                  "WHERE id = %s", (w["k"],))
    await sign_in(client, "admin@acme.test")
    pid = await _provider(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {"provider": {"provider_id": pid}}})
    ids = []
    for _ in range(2):
        r = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()
        assert r["investigation_id"] == r["id"]
        assert await engine.run_analysis(uuid.UUID(r["id"]), transport=Fakes()) == "succeeded"
        ids.append(r["id"])
    r = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations", json={"request": "Other hosts?"})).json()
    assert r["investigation_id"] == ids[1]
    fakes = Fakes()
    assert await engine.run_analysis(uuid.UUID(r["id"]), transport=fakes) == "succeeded"
    so_far = [m for m in fakes.sent[0]["messages"] if m["role"] == "user"][-1]["content"]
    second = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[1]
    assert second["id"] == ids[1] and '"step": ' in so_far
    # the second investigation's query, not the first one's too
    assert so_far.count("SigninLogs | summarize count() by ResultType") == 1


class Wanderer(Fakes):
    """A model that keeps looking around and gives its verdict only when the turn forces it."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != "llm.local":
            return await super().handle_async_request(request)
        body = json.loads(request.content)
        if triage := _triage(body):
            return triage
        self.sent.append(body)
        forced = (body.get("tool_choice") or {}).get("function", {}).get("name")
        # Forced, it first gives the bare minimum (no severity, no events), then completes it when sent back.
        complete = sum(1 for b in self.sent if (b.get("tool_choice") or {}).get("function")) > 1
        name, args = ("propose_verdict", {
            "outcome": "benign", "confidence": 0.4, "summary": "Not enough evidence in the turns given.",
            "evidence": [], "category": "identity_access", "source_update": {"comment": "Nexum: benign."},
            **({"severity": {"value": "low", "reason": "Nothing found."}, "events": []} if complete else {})}) \
            if forced == "propose_verdict" else ("related_alarms", {"value": "a.ferri@bancaorizzonte.it"})
        msg = {"role": "assistant", "content": None, "tool_calls": [
            {"id": f"w{len(self.sent)}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}
        return httpx.Response(200, json={"choices": [{"message": msg}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}})


class PartOnly(Wanderer):
    """Sent back for a missing part, it gives that part alone."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        resp = await super().handle_async_request(request)
        if request.url.host == "llm.local" and b"Nothing found." in resp.content:
            data = resp.json()
            data["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"] = json.dumps(
                {"severity": {"value": "low", "reason": "Nothing found."}, "events": [], "source_update": {"comment": ""}})
            return httpx.Response(200, json=data)
        return resp


async def test_a_verdict_sent_back_keeps_the_parts_it_had(client, simulated):
    w = world()
    await sign_in(client, "admin@acme.test")
    pid = await _provider(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "provider": {"provider_id": pid}, "queries": {"allowed_tables": [], "max_window_hours": 72, "max_rows": 1000,
                                                      "max_queries": 1, "screening": False}}})
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    assert await engine.run_analysis(uuid.UUID(run_id), transport=PartOnly()) == "succeeded"
    verdict = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]["result"]["verdict"]
    assert verdict["source_update"]["comment"] == "Nexum: benign." and verdict["outcome"] == "benign"
    assert verdict["severity"]["to"] == "low" and verdict["events"] == []


class LateVerdict(Fakes):
    """A model that never gives a complete verdict until the very last closing turn."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != "llm.local":
            return await super().handle_async_request(request)
        body = json.loads(request.content)
        if triage := _triage(body):
            return triage
        self.sent.append(body)
        args = {"outcome": "benign", "confidence": 0.4, "summary": "Little evidence.", "evidence": [],
                "category": "identity_access", "source_update": {"comment": "Nexum: benign."}}
        msg = {"role": "assistant", "content": None, "tool_calls": [{"id": f"l{len(self.sent)}", "type": "function",
               "function": {"name": "propose_verdict", "arguments": json.dumps(args)}}]}
        return httpx.Response(200, json={"choices": [{"message": msg}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}})


async def test_the_verdict_has_its_own_turns_whatever_the_query_limit(client, simulated):
    """A model that keeps proposing an incomplete verdict: it is sent back while closing turns are left, then the
    last one is taken as it is. The run ends with a verdict, never "no result", even with one query allowed."""
    w = world()
    await sign_in(client, "admin@acme.test")
    pid = await _provider(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "provider": {"provider_id": pid},
        "queries": {"allowed_tables": [], "max_window_hours": 72, "max_rows": 1000, "max_queries": 1,
                    "screening": False}}})
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    fakes = LateVerdict()
    assert await engine.run_analysis(uuid.UUID(run_id), transport=fakes) == "succeeded"
    assert len(fakes.sent) == agent.VERDICT_TURNS  # proposed at once: the closing turns start there
    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    assert inv["result"]["verdict"]["outcome"] == "benign"


class Stubborn(Fakes):
    """A model whose server ignores the forced tool (as Ollama does): on a closing turn it calls a query once more."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != "llm.local":
            return await super().handle_async_request(request)
        body = json.loads(request.content)
        if triage := _triage(body):
            return triage
        self.sent.append(body)
        offered = {t["function"]["name"] for t in body.get("tools") or []}
        if "query_source" in offered or len(self.sent) == 1 or self.sent[-2].get("tools") != body.get("tools"):
            name, args = "query_source", {"query": "SigninLogs | take 5", "purpose": "Look again."}
        else:
            name, args = "propose_verdict", {
                "outcome": "benign", "confidence": 0.6, "summary": "Nothing unusual.", "evidence": [],
                "category": "identity_access", "severity": {"value": "low", "reason": "Nothing found."},
                "events": [], "source_update": {"comment": "Nexum: benign."}}
        msg = {"role": "assistant", "content": None, "tool_calls": [{"id": f"s{len(self.sent)}", "type": "function",
               "function": {"name": name, "arguments": json.dumps(args)}}]}
        return httpx.Response(200, json={"choices": [{"message": msg}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}})


async def test_a_closing_turn_runs_no_tool_but_the_verdict(client, simulated):
    """On the verdict's turns only propose_verdict runs: a query called anyway is not run and the model is told
    to give the verdict, which it then does."""
    w = world()
    await sign_in(client, "admin@acme.test")
    pid = await _provider(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "provider": {"provider_id": pid},
        "queries": {"allowed_tables": [], "max_window_hours": 72, "max_rows": 1000, "max_queries": 1,
                    "screening": False}}})
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    fakes = Stubborn()
    assert await engine.run_analysis(uuid.UUID(run_id), transport=fakes) == "succeeded"
    closing = [b for b in fakes.sent if (b.get("tool_choice") or {}).get("function")]
    refused = [json.loads(m["content"]) for m in closing[-1]["messages"] if m["role"] == "tool"]
    assert any(r.get("status") == "not_run" for r in refused)
    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    assert inv["result"]["verdict"]["outcome"] == "benign"
    assert sum(1 for s in inv["steps"] if s["kind"] == "query") <= 7  # nothing run on the closing turns


async def test_the_last_turn_forces_the_verdict(client, simulated):
    """Out of turns, the investigation still ends with a verdict: the closing turn forces it."""
    w = world()
    await sign_in(client, "admin@acme.test")
    pid = await _provider(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    r = await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "provider": {"provider_id": pid}, "verdict_check": {"mode": "warn", "provider_id": None, "correct": False},
        "queries": {"allowed_tables": [], "max_window_hours": 72, "max_rows": 1000, "max_queries": 1,
                    "screening": False}}})
    assert r.status_code == 200, r.text
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    fakes = Wanderer()
    assert await engine.run_analysis(uuid.UUID(run_id), transport=fakes) == "succeeded"
    forced = [b.get("tool_choice") for b in fakes.sent]
    assert forced[-2:] == [{"type": "function", "function": {"name": "propose_verdict"}}] * 2
    # 1 query + 6 screening turns, then the verdict's own turns: the forced draft, sent back, completed.
    assert all(f is None for f in forced[:-2]) and len(fakes.sent) == 9
    sent_back = json.loads([m for m in fakes.sent[-1]["messages"] if m["role"] == "tool"][-1]["content"])
    assert sent_back["status"] == "incomplete" and set(sent_back["missing"]) == {"severity", "events", "questions"}
    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    verdict = inv["result"]["verdict"]
    assert verdict["outcome"] == "benign" and verdict["severity"]["to"] == "low" and verdict["events"] == []


class Forgetful(Fakes):
    """A model that first proposes its verdict without the comment for the source."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != "llm.local":
            return await super().handle_async_request(request)
        body = json.loads(request.content)
        if triage := _triage(body):
            return triage
        self.sent.append(body)
        comment = "Nexum: benign, a known admin." if len(self.sent) > 1 else ""
        args = {"outcome": "benign", "confidence": 0.9, "summary": "Known admin.", "evidence": [],
                "category": "identity_access", "severity": {"value": "low", "reason": "Admin."}, "events": [],
                "source_update": {"comment": comment}}
        msg = {"role": "assistant", "content": None, "tool_calls": [{"id": f"f{len(self.sent)}", "type": "function",
               "function": {"name": "propose_verdict", "arguments": json.dumps(args)}}]}
        return httpx.Response(200, json={"choices": [{"message": msg}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}})


async def test_a_verdict_without_the_comment_is_sent_back(client, simulated):
    w = world()
    await sign_in(client, "admin@acme.test")
    pid = await _provider(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    assert (await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "provider": {"provider_id": pid}}})).status_code == 200
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    fakes = Forgetful()
    assert await engine.run_analysis(uuid.UUID(run_id), transport=fakes) == "succeeded"
    sent_back = json.loads([m for m in fakes.sent[1]["messages"] if m["role"] == "tool"][-1]["content"])
    assert set(sent_back["missing"]) == {"source_update.comment", "questions"}
    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    assert inv["result"]["verdict"]["source_update"]["comment"] == "Nexum: benign, a known admin."


async def test_every_run_has_its_own_query_budget(client, simulated):
    w = world()
    with owner_conn() as c:
        c.execute("UPDATE connectors SET simulated = true, config = config || '{\"workspace_name\": \"bo-sentinel\"}' "
                  "WHERE id = %s", (w["k"],))
    await sign_in(client, "admin@acme.test")
    pid = await _provider(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    assert (await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "provider": {"provider_id": pid},
        "queries": {"allowed_tables": [], "max_window_hours": 72, "max_rows": 1000, "max_queries": 1,
                    "screening": False}}})).status_code == 200

    def first_query(inv):
        return next(s for s in inv["steps"] if s["kind"] == "query")

    for _ in range(2):  # the second investigation is not held by the first one's query
        run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
        assert await engine.run_analysis(uuid.UUID(run_id), transport=Fakes()) == "succeeded"
        inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
        assert first_query(inv)["status"] == "ok"
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations",
                                json={"request": "Other sign-ins of the account?"})).json()["id"]
    assert await engine.run_analysis(uuid.UUID(run_id), transport=Fakes()) == "succeeded"
    follow = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    assert first_query(follow)["status"] == "ok"  # a request looks at something, whatever was used before it
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations/{run_id}/reject",
                          json={"version": follow["version"], "reason": "Look again.", "investigate_again": True})
    assert r.status_code == 204
    again = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    assert await engine.run_analysis(uuid.UUID(again["id"]), transport=Fakes()) == "succeeded"
    again = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    assert first_query(again)["status"] == "ok"


class CutOff(Fakes):
    """A model whose first verdict is cut at the length limit."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != "llm.local":
            return await super().handle_async_request(request)
        body = json.loads(request.content)
        if triage := _triage(body):
            return triage
        self.sent.append(body)
        args = {"outcome": "benign", "confidence": 0.9, "summary": "Known admin.", "evidence": [],
                "category": "identity_access", "source_update": {"comment": "Nexum: benign."}}
        cut = len(self.sent) == 1
        msg = {"role": "assistant", "content": None, "tool_calls": [{"id": f"c{len(self.sent)}", "type": "function",
               "function": {"name": "propose_verdict", "arguments": "{\"outcome\": \"ben" if cut else json.dumps(args)}}]}
        return httpx.Response(200, json={"choices": [{"message": msg, "finish_reason": "length" if cut else "tool_calls"}],
                                         "usage": {"prompt_tokens": 1, "completion_tokens": 1}})


async def test_a_reply_cut_off_is_asked_again_shorter(client, simulated):
    w = world()
    await sign_in(client, "admin@acme.test")
    pid = await _provider(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    assert (await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "provider": {"provider_id": pid}}})).status_code == 200
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    fakes = CutOff()
    assert await engine.run_analysis(uuid.UUID(run_id), transport=fakes) == "succeeded"
    assert fakes.sent[0]["max_tokens"] == 32_000  # the model's own limit, automatic for its window
    asked = fakes.sent[1]["messages"][-1]["content"]
    assert "cut off at the length limit" in asked
    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    assert inv["result"]["verdict"]["source_update"]["comment"] == "Nexum: benign."


class SameQuery(Fakes):
    """A model that sends one query three times, without its period, then concludes."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        got = await super().handle_async_request(request)
        if request.url.host == "llm.local" and 0 < len(self.sent) <= 3 and b"classify_alarm" not in got.content:
            data = got.json()
            data["choices"][0]["message"]["tool_calls"][0]["function"] = {"name": "query_source", "arguments": json.dumps(
                {"query": "SigninLogs | summarize count() by ResultType", "purpose": "Sign-ins"})}
            return httpx.Response(200, json=data)
        return got


async def test_the_same_query_without_a_period_runs_once(client, simulated):
    w = world()
    with owner_conn() as c:
        c.execute("UPDATE connectors SET simulated = true, config = config || '{\"workspace_name\": \"bo-sentinel\"}' "
                  "WHERE id = %s", (w["k"],))
        c.execute("UPDATE alarms SET first_event_at = now() - interval '1 hour', last_event_at = now() - interval '1 hour'")
    await sign_in(client, "admin@acme.test")
    pid = await _provider(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {"provider": {"provider_id": pid}}})
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    model = SameQuery()
    assert await engine.run_analysis(uuid.UUID(run_id), transport=model) == "succeeded"
    steps = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]["steps"]
    assert [s["status"] for s in steps if s["kind"] == "query"] == ["ok"]
    answers = [m["content"] for m in model.sent[-1]["messages"] if m["role"] == "tool"]
    assert sum("Same query and window as step" in a for a in answers) == 2
