"""AI analysis: settings on three levels, providers, the analysis engine (against a fake model and a fake Mentis),
automatic analysis, usage; System status of the platform."""

import json
import uuid

import httpx

from app.ai import engine, runs
from app.core.db import session_scope
from app.core.heartbeat import beat
from app.core.redis import get_redis
from tests.conftest import make_alarm, make_connector, make_organization, make_tenant, make_user, owner_conn, sign_in
from tests.test_alarms import browser

CUSTOMER = "11111111-1111-4111-8111-111111111111"


def _fake_model(body: dict) -> dict:
    """An OpenAI-compatible model that looks up related alarms, asks Mentis, then concludes."""
    tools = {t["function"]["name"] for t in body.get("tools") or []}
    called = [c["function"]["name"] for m in body["messages"] if m.get("role") == "assistant" for c in m.get("tool_calls") or []]
    if not tools:
        msg = {"role": "assistant", "content": "OK"}
    else:
        if "related_alarms" in tools and "related_alarms" not in called:
            name, args = "related_alarms", {"value": "a.ferri@bancaorizzonte.it"}
        elif "organization_context" in tools and "organization_context" not in called:
            name, args = "organization_context", {"question": "Procedure for an unusual sign-in of a.ferri"}
        elif "submit_answer" in tools:
            name, args = "submit_answer", {"answer": "The account signed in from a Tor exit node: treat it as compromised."}
        else:
            name, args = "submit_analysis", {
                "hypothesis": "Likely account compromise of a.ferri@bancaorizzonte.it.",
                "evidence": [{"finding": "Sign-in from 185.220.101.4 (Tor exit).", "source": "alarm"}],
                "recommendations": "Reset the password, revoke sessions.", "proposed_outcome": "true_positive_malicious",
                "confidence": 0.8}
        msg = {"role": "assistant", "content": None, "tool_calls": [
            {"id": f"call_{len(called)}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}
    return {"choices": [{"message": msg}], "usage": {"prompt_tokens": 100, "completion_tokens": 20}}


class Fakes(httpx.AsyncBaseTransport):
    """A fake model behind an OpenAI-compatible endpoint, and a Mentis answering on one customer."""

    def __init__(self):
        self.sent: list[dict] = []
        self.mentis_questions: list[str] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/chat/completions"):
            body = json.loads(request.content)
            self.sent.append(body)
            return httpx.Response(200, json=_fake_model(body))
        if path.endswith("/api/v1/me"):
            return httpx.Response(200, json={"name": "nexum", "kind": "tenant", "scopes": ["chat:ask"],
                                             "expires_at": "2099-01-01T00:00:00Z", "customers": []})
        if path.endswith("/api/v1/chats"):
            body = json.loads(request.content)
            assert body["customer_id"] == CUSTOMER
            self.mentis_questions.append(body["question"])
            return httpx.Response(202, json={"chat": {"id": "c1"}, "question": {}, "answer": {"id": "m1", "status": "pending"}})
        if path.endswith("/chats/c1/messages/m1"):
            return httpx.Response(200, json={"id": "m1", "status": "ok", "content": "Procedure: call the IT contact [1].",
                                             "citations": [{"n": 1, "document": "Playbook.pdf", "page": "3",
                                                            "text": "Call the IT contact on duty."}]})
        return httpx.Response(404)


def world():
    tid = make_tenant("Acme SOC")
    bo = make_organization(tid, "Banca Orizzonte")
    k = make_connector(tid, bo, "BO-PROD")
    make_user("admin@acme.test", "tenant_admin", tid)
    make_user("lead@acme.test", "soc_lead", tid)
    make_user("root@nexum.test", "super_admin")
    alarm = make_alarm(tid, bo, k, "Sign-in of a.ferri from an unusual country", "high", minutes_ago=2)
    with owner_conn() as c:
        for typ, value in (("account", "a.ferri@bancaorizzonte.it"), ("host", "BO-WS-0114"), ("ip", "10.10.4.7"),
                           ("ip", "185.220.101.4")):
            c.execute("INSERT INTO alarm_entities (tenant_id, alarm_id, type, value) VALUES (%s,%s,%s,%s)",
                      (tid, alarm, typ, value))
    return dict(tid=tid, bo=bo, k=k, alarm=alarm)


async def _provider(admin) -> str:
    r = await admin.post("/api/v1/ai/providers", json={"name": "Local vLLM", "kind": "openai_compatible",
                                                       "model": "qwen", "endpoint": "http://llm.local/v1"})
    assert r.status_code == 201, r.text
    assert "api_key" not in r.json()
    return r.json()["id"]


async def test_settings_inherit_customize_and_enforced_rules(client):
    w = world()
    await sign_in(client, "root@nexum.test")
    p = (await client.get("/api/v1/platform/ai")).json()
    r = await client.patch("/api/v1/platform/ai", json={"version": p["version"], "sections": {
        "enforced": {"no_raw_logs": True, "max_analyses_per_hour": 50, "max_tokens_per_day": 1000000},
        "limits": {"analyses_per_hour": 40, "tokens_per_day": 900000}}})
    assert r.status_code == 200, r.text

    async with browser() as admin:
        await sign_in(admin, "admin@acme.test")
        t = (await admin.get("/api/v1/ai/settings")).json()
        assert t["source"]["limits"] == "platform" and t["effective"]["limits"]["analyses_per_hour"] == 40
        # Above the platform maximum, or relaxing an enforced rule: refused.
        r = await admin.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
            "limits": {"analyses_per_hour": 80, "tokens_per_day": 1000}}})
        assert r.status_code == 422 and r.json()["error"]["code"] == "ai_limit_above_platform"
        r = await admin.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
            "data": {"raw_logs": True, "exclude_llm": False}}})
        assert r.status_code == 422 and r.json()["error"]["code"] == "ai_rule_enforced"
        pid = await _provider(admin)
        key = "mk-0123456789abcdef"
        t = (await admin.patch("/api/v1/ai/settings", json={"version": t["version"], "mentis_key": key, "sections": {
            "mode": {"mode": "hybrid"}, "provider": {"provider_id": pid}, "mentis": {"url": "https://mentis.test"},
            "limits": {"analyses_per_hour": 20, "tokens_per_day": 1000}}})).json()
        assert t["source"]["mode"] == "tenant" and t["mentis_key_set"] and "0123456789ab" not in json.dumps(t)
        assert t["mentis_key_hint"] == "••••••••cdef"
        # Organization: its own mode; restoring a section brings back the tenant value.
        o = (await admin.get(f"/api/v1/organizations/{w['bo']}/ai")).json()
        assert o["effective"]["mode"]["mode"] == "hybrid" and o["source"]["mode"] == "tenant"
        assert any(x["id"] == pid for x in o["providers"])
        o = (await admin.patch(f"/api/v1/organizations/{w['bo']}/ai", json={"version": o["version"], "sections": {
            "mode": {"mode": "llm"}, "knowledge_base": {"customer_id": CUSTOMER, "name": "Banca"}}})).json()
        assert o["effective"]["mode"]["mode"] == "llm" and o["source"]["mode"] == "organization"
        o = (await admin.patch(f"/api/v1/organizations/{w['bo']}/ai",
                               json={"version": o["version"], "sections": {"mode": None}})).json()
        assert o["source"]["mode"] == "tenant"
        stale = await admin.patch(f"/api/v1/organizations/{w['bo']}/ai", json={"version": 1, "sections": {"mode": None}})
        assert stale.status_code == 409
    async with browser() as lead:
        await sign_in(lead, "lead@acme.test")
        assert (await lead.get("/api/v1/ai/settings")).status_code == 403
    with owner_conn() as c:
        actions = [r[0] for r in c.execute("SELECT action FROM audit_log WHERE action LIKE 'ai.%' ORDER BY id")]
    assert actions.count("ai.settings.updated") == 4 and "ai.provider.created" in actions


async def test_hybrid_analysis_end_to_end(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    pid = await _provider(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "mentis_key": "k", "sections": {
        "mode": {"mode": "hybrid"}, "provider": {"provider_id": pid}, "mentis": {"url": "https://mentis.test"}}})
    o = (await client.get(f"/api/v1/organizations/{w['bo']}/ai")).json()
    await client.patch(f"/api/v1/organizations/{w['bo']}/ai", json={"version": o["version"], "sections": {
        "knowledge_base": {"customer_id": CUSTOMER, "name": "Banca Orizzonte"}}})

    r = await client.post(f"/api/v1/alarms/{w['alarm']}/ai-runs")
    assert r.status_code == 201 and r.json()["status"] == "queued"
    again = await client.post(f"/api/v1/alarms/{w['alarm']}/ai-runs")
    assert again.status_code == 409 and again.json()["error"]["code"] == "ai_analysis_running"

    fakes = Fakes()
    status = await engine.run_analysis(uuid.UUID(r.json()["id"]), transport=fakes)
    assert status == "succeeded"
    run = (await client.get(f"/api/v1/alarms/{w['alarm']}/ai-runs")).json()[0]
    res = run["result"]
    assert run["status"] == "succeeded" and res["mode"] == "hybrid"
    assert res["proposed_outcome"] == "true_positive_malicious" and 0 < res["confidence"] <= 1
    assert [s["tool"] for s in res["steps"]] == ["related_alarms", "organization_context"]
    assert "a.ferri@bancaorizzonte.it" in res["hypothesis"]
    sent = json.dumps(fakes.sent)
    assert "BO-WS-0114" in sent and "10.10.4.7" in sent  # private models: the alarm goes as it is
    assert "\"raw\"" not in sent  # raw logs are off by default
    assert fakes.mentis_questions and "a.ferri" in fakes.mentis_questions[0]
    journal = (await client.get(f"/api/v1/alarms/{w['alarm']}/journal")).json()
    assert journal[0]["details"]["event"] == "ai_analysis" and journal[0]["author_label"] == "AI"
    with owner_conn() as c:
        calls = c.execute("SELECT service, outcome, input_tokens > 0 FROM ai_requests ORDER BY id").fetchall()
    assert [x[0] for x in calls] == ["llm", "llm", "mentis", "llm"] and all(x[1] == "succeeded" for x in calls)
    usage = (await client.get("/api/v1/ai/usage")).json()["services"]
    assert {u["kind"] for u in usage} == {"llm", "mentis"}
    assert next(u for u in usage if u["kind"] == "llm")["requests_24h"] == 3


async def test_mentis_mode_and_exclusion(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "mentis_key": "k", "sections": {
        "mentis": {"url": "https://mentis.test"}}})
    o = (await client.get(f"/api/v1/organizations/{w['bo']}/ai")).json()
    # Excluded from the language model: the analysis runs on Mentis only.
    await client.patch(f"/api/v1/organizations/{w['bo']}/ai", json={"version": o["version"], "sections": {
        "knowledge_base": {"customer_id": CUSTOMER}, "data": {"raw_logs": False, "exclude_llm": True}}})
    run = (await client.post(f"/api/v1/alarms/{w['alarm']}/ai-runs")).json()
    fakes = Fakes()
    assert await engine.run_analysis(uuid.UUID(run["id"]), transport=fakes) == "succeeded"
    res = (await client.get(f"/api/v1/alarms/{w['alarm']}/ai-runs")).json()[0]["result"]
    assert res["mode"] == "mentis" and "excluded_from_llm" in res["notes"] and res["proposed_outcome"] is None
    assert res["evidence"][0]["finding"].startswith("[1] Playbook.pdf") and not fakes.sent


async def test_mentis_mode_without_a_customer_fails_without_calling_mentis(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "mentis_key": "k", "sections": {
        "mode": {"mode": "mentis"}, "mentis": {"url": "https://mentis.test"}}})
    run = (await client.post(f"/api/v1/alarms/{w['alarm']}/ai-runs")).json()
    fakes = Fakes()
    assert await engine.run_analysis(uuid.UUID(run["id"]), transport=fakes) == "failed"
    r = (await client.get(f"/api/v1/alarms/{w['alarm']}/ai-runs")).json()[0]
    assert r["error_code"] == "mentis_no_knowledge_base" and not fakes.mentis_questions
    with owner_conn() as c:  # a setting to fix, not a Mentis request: not counted in the service figures
        assert c.execute("SELECT count(*) FROM ai_requests WHERE service = 'mentis'").fetchone()[0] == 0


async def test_no_provider_fails_with_a_reason(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    run = (await client.post(f"/api/v1/alarms/{w['alarm']}/ai-runs")).json()
    assert await engine.run_analysis(uuid.UUID(run["id"])) == "failed"
    r = (await client.get(f"/api/v1/alarms/{w['alarm']}/ai-runs")).json()[0]
    assert r["error_code"] == "no_provider"


async def test_automatic_analysis_is_queued_from_the_threshold(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "automatic": {"enabled": True, "min_severity": "critical", "max_iterations": 4}}})
    async with session_scope("platform") as db:
        assert (await runs.queue_automatic(db))["queued"] == 0  # the alarm is high, below critical
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "automatic": {"enabled": True, "min_severity": "high", "max_iterations": 4, "kind": "analysis"}}})
    async with session_scope("platform") as db:
        assert (await runs.queue_automatic(db))["queued"] == 1
    async with session_scope("platform") as db:
        assert (await runs.queue_automatic(db))["queued"] == 0  # once per alarm
    r = (await client.get(f"/api/v1/alarms/{w['alarm']}/ai-runs")).json()
    assert r[0]["trigger"] == "automatic" and r[0]["status"] == "queued"
    assert await get_redis().xlen("ai.runs") == 1  # AI runs have their own queue


async def test_platform_status_shows_components_and_instances(client):
    world()
    await beat(get_redis(), "worker", "w-1", concurrency=4, running=0)
    await beat(get_redis(), "scheduler", "s-1", leader=True)
    await sign_in(client, "root@nexum.test")
    d = (await client.get("/api/v1/platform/status")).json()
    comps = {c["name"]: c["status"] for c in d["components"]}
    assert comps == {"database": "ok", "redis": "ok", "worker": "ok", "scheduler": "ok"}
    assert {i["service"] for i in d["instances"]} == {"worker", "scheduler"}
    assert d["tenants"][0]["sources"] == 1
    async with browser() as admin:
        await sign_in(admin, "admin@acme.test")
        assert (await admin.get("/api/v1/platform/status")).status_code == 403


async def test_organization_page_respects_scope(client):
    w = world()
    other = make_organization(w["tid"], "Energia Nord")
    ana = make_user("ana@acme.test", "analyst", w["tid"])
    with owner_conn() as c:
        c.execute("INSERT INTO user_organizations (user_id, organization_id, tenant_id) VALUES (%s,%s,%s)",
                  (ana, w["bo"], w["tid"]))
    await sign_in(client, "ana@acme.test")
    assert (await client.get(f"/api/v1/organizations/{w['bo']}")).status_code == 200
    assert (await client.get(f"/api/v1/organizations/{other}")).status_code == 404


async def test_mentis_wait_is_a_setting_from_1_to_15_minutes(client):
    world()
    await sign_in(client, "admin@acme.test")
    t = (await client.get("/api/v1/ai/settings")).json()
    assert t["effective"]["mentis"]["answer_minutes"] == 10
    for bad in (0, 16):
        r = await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
            "mentis": {"url": "https://mentis.test", "answer_minutes": bad}}})
        assert r.status_code == 422, r.text
    r = await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "mentis": {"url": "https://mentis.test", "answer_minutes": 12}}})
    assert r.status_code == 200, r.text
    assert r.json()["effective"]["mentis"]["answer_minutes"] == 12


async def test_mentis_ask_waits_as_long_as_set(monkeypatch):
    from app.ai import llm, mentis

    class Slow(httpx.AsyncBaseTransport):
        polls = 0

        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/chats"):
                return httpx.Response(202, json={"chat": {"id": "c1"}, "answer": {"id": "m1", "status": "pending"}})
            Slow.polls += 1
            done = Slow.polls >= 3
            return httpx.Response(200, json={"id": "m1", "status": "ok" if done else "pending", "content": "ok", "citations": []})

    monkeypatch.setattr(mentis, "POLL_EVERY", 0.01)
    answer, _ = await mentis.ask("https://mentis.test", "k", CUSTOMER, "q", Slow(), wait_s=5)
    assert answer["status"] == "ok"
    Slow.polls = -1000
    try:
        await mentis.ask("https://mentis.test", "k", CUSTOMER, "q", Slow(), wait_s=0.05)
        raise AssertionError("expected a timeout")
    except llm.LlmError as exc:
        assert exc.code == "mentis_timeout"


async def test_section_saved_before_a_new_field_reads_with_its_default(client):
    w = world()
    with owner_conn() as c:
        c.execute("INSERT INTO ai_settings (id, level, tenant_id, data, version) VALUES (%s, 'tenant', %s, %s, 1)",
                  (str(uuid.uuid4()), w["tid"], json.dumps({"mentis": {"url": "https://mentis.test", "old": 1}})))
    await sign_in(client, "admin@acme.test")
    t = (await client.get("/api/v1/ai/settings")).json()
    assert t["own"]["mentis"] == {"url": "https://mentis.test", "answer_minutes": 10, "max_consultations": 5}
    assert t["effective"]["mentis"]["answer_minutes"] == 10


async def test_question_in_the_assistant_uses_the_conversation_and_stays_out_of_the_journal(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    pid = await _provider(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "mode": {"mode": "llm"}, "provider": {"provider_id": pid}}})
    fakes = Fakes()
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/ai-runs")
    assert await engine.run_analysis(uuid.UUID(r.json()["id"]), transport=fakes) == "succeeded"
    q = await client.post(f"/api/v1/alarms/{w['alarm']}/ai-runs", json={"question": "Is the source IP known to us?"})
    assert q.status_code == 201 and q.json()["kind"] == "question" and q.json()["question"] == "Is the source IP known to us?"
    fakes.sent.clear()
    assert await engine.run_analysis(uuid.UUID(q.json()["id"]), transport=fakes) == "succeeded"
    runs = (await client.get(f"/api/v1/alarms/{w['alarm']}/ai-runs")).json()
    assert runs[0]["kind"] == "question" and "Tor exit" in runs[0]["result"]["answer"]
    sent = json.dumps(fakes.sent[-1])
    assert "Is the source IP known to us?" in sent and "Likely account compromise" in sent  # the earlier analysis
    journal = (await client.get(f"/api/v1/alarms/{w['alarm']}/journal")).json()
    ai_entries = [e for e in journal if e["author_label"] == "AI"]
    assert len(ai_entries) == 1 and ai_entries[0]["details"]["event"] == "ai_analysis"
    assert "Reset the password" in ai_entries[0]["body"]  # the journal holds the whole analysis


async def test_feedback_on_a_reply_is_one_per_analyst_and_can_be_taken_back(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    pid = await _provider(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "mode": {"mode": "llm"}, "provider": {"provider_id": pid}}})
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/ai-runs")
    run_id = r.json()["id"]
    url = f"/api/v1/alarms/{w['alarm']}/ai-runs/{run_id}/feedback"
    assert (await client.put(url, json={"value": 1})).json()["error"]["code"] == "ai_feedback_unfinished"  # still queued
    assert await engine.run_analysis(uuid.UUID(run_id), transport=Fakes()) == "succeeded"
    assert (await client.put(url, json={"value": 1})).status_code == 204
    assert (await client.put(url, json={"value": -1})).status_code == 204  # changes the same row
    runs = (await client.get(f"/api/v1/alarms/{w['alarm']}/ai-runs")).json()
    assert runs[0]["feedback"] == -1
    with owner_conn() as c:
        assert c.execute("SELECT count(*) FROM ai_run_feedback WHERE run_id = %s", (run_id,)).fetchone()[0] == 1
        assert c.execute("SELECT count(*) FROM audit_log WHERE action = 'ai.feedback.saved'").fetchone()[0] == 2
    assert (await client.put(url, json={"value": None})).status_code == 204
    assert (await client.get(f"/api/v1/alarms/{w['alarm']}/ai-runs")).json()[0]["feedback"] is None
    assert (await client.put(url, json={"value": 2})).status_code == 422
    other = f"/api/v1/alarms/{w['alarm']}/ai-runs/{uuid.uuid4()}/feedback"
    assert (await client.put(other, json={"value": 1})).status_code == 404


async def test_queue_trend_counts_received_and_open(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    r = await client.get("/api/v1/alarms/trend")
    assert r.status_code == 200, r.text
    d = r.json()
    assert len(d["received_by_hour"]) == 24 and sum(d["received_by_hour"][-2:]) >= 1 and d["received_24h"] >= 1
    # (the last two hours: the alarm is 2 minutes old, so in the first minutes of an hour it is in the previous one)
    assert sum(d["open_by_severity"].values()) >= 1 and d["closed_24h"] == 0
    assert w["alarm"]
