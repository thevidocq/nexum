"""The investigation's stages: classification (the original event and Mentis), screening (the model's queries in
cascade, guided by the category and the organization's instructions, on the source's stored schema), enrichment of
what emerged through Mentis, verdict. Also: tables the source does not have, automatic investigations."""

import json
import uuid

import httpx

from app.ai import engine
from app.ai.runs import queue_automatic
from app.cases import grouping
from app.core.db import session_scope
from app.investigation import schema as source_schema
from tests.conftest import owner_conn, sign_in
from tests.test_ai import CUSTOMER, _provider, world
from tests.test_ai import Fakes as MentisFakes
from tests.test_investigation import Fakes, _triage, simulated  # noqa: F401  (fixture)


class Model(Fakes):
    """The simulator, Mentis, and a model that classifies, queries, then proposes a verdict twice (draft, final)."""

    def __init__(self, category: str = "identity_access", answers: list | None = None):
        super().__init__()
        self.mentis = MentisFakes()
        self.category = category
        self.answers = answers if answers is not None else [
            {"question": "Did the sign-in succeed?", "status": "confirmed", "answer": "Yes.", "steps": [3]}]

    async def handle_async_request(self, request):
        if request.url.host == "mentis.test":
            return await self.mentis.handle_async_request(request)
        if request.url.host != "llm.local":
            return await self.sim.handle_async_request(request)
        body = json.loads(request.content)
        if triage := _triage(body):
            self.sent.append(body)
            return triage
        self.sent.append(body)
        n = sum(len(m.get("tool_calls") or []) for m in body["messages"] if m.get("role") == "assistant")
        verdict = {"outcome": "true_positive_malicious", "confidence": 0.8, "summary": "s", "analysis": "a",
                   "evidence": [], "source_update": {"comment": "c"}, "category": self.category,
                   "severity": {"value": "high", "reason": "r"},
                   "events": [{"title": "Sign-in", "status": "confirmed", "steps": [2, 3]}],
                   "reclassification_reason": "The sign-in came from a link in a mail (step 3).",
                   "questions": self.answers}
        name, args = [
            ("describe_table", {"table": "SigninLogs"}),
            ("query_source", {"query": "SigninLogs\n| project IPAddress, UserPrincipalName, Location\n| take 20",
                              "purpose": "Recent sign-ins"}),
            ("query_source", {"query": "Firewall_CL | take 5", "purpose": "Firewall"}),
            ("propose_verdict", verdict),
            ("propose_verdict", verdict | {"confidence": 0.9}),
        ][min(n, 4)]
        msg = {"role": "assistant", "content": None, "tool_calls": [
            {"id": f"c{n}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}
        return httpx.Response(200, json={"choices": [{"message": msg}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}})


async def _setup(client, mentis: bool = False) -> dict:
    w = world()
    with owner_conn() as c:
        c.execute("UPDATE connectors SET simulated = true, config = config || '{\"workspace_name\": \"bo-sentinel\"}' "
                  "WHERE id = %s", (w["k"],))
    await sign_in(client, "admin@acme.test")
    pid = await _provider(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    sections = {"provider": {"provider_id": pid},
                "investigation": {"instructions": "Sign-ins from Switzerland are normal for this customer."}}
    if mentis:
        sections["mentis"] = {"url": "https://mentis.test"}
    r = await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": sections,
                                                         **({"mentis_key": "k"} if mentis else {})})
    assert r.status_code == 200, r.text
    if mentis:
        o = (await client.get(f"/api/v1/organizations/{w['bo']}/ai")).json()
        await client.patch(f"/api/v1/organizations/{w['bo']}/ai", json={"version": o["version"], "sections": {
            "knowledge_base": {"customer_id": CUSTOMER, "name": "Banca Orizzonte"}}})
    return w


async def test_stages_with_mentis_schema_and_guidance(client, simulated):  # noqa: F811
    w = await _setup(client, mentis=True)
    assert await source_schema.refresh(w["k"], transport=Fakes().sim) == "ok"
    async with session_scope("tenant", w["tid"]) as db:
        stored = await source_schema.stored(db, w["k"])
    by_name = {t["name"]: t for t in stored.tables}
    assert by_name["SigninLogs"]["has_data"] and not by_name["Syslog"]["has_data"]

    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    fakes = Model()
    assert await engine.run_analysis(uuid.UUID(run_id), transport=fakes) == "succeeded"
    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    steps = [(s["kind"], s["data"]["stage"], s["status"]) for s in inv["steps"]]
    assert steps == [
        ("triage", "classification", "ok"),    # one classification: the model's, with Mentis's knowledge in it
        ("query", "screening", "ok"),
        ("context", "screening", "ok"),        # what the query brought up, asked while the model goes on
        ("query", "screening", "refused"),     # a table the source does not have: never sent
        ("context", "screening", "ok"),        # the whole picture, before the verdict is final
        ("verdict", "verdict", "ok"),
    ]
    follow, picture = inv["steps"][2]["data"], inv["steps"][4]["data"]
    assert follow["about_step"] == 2 and not follow["final"] and picture["final"]
    assert inv["result"]["verdict"]["sources"] == ["[1] Playbook.pdf (p. 3)"]  # one document, one number
    # The answer reaches the model as soon as it comes, at the latest with the draft verdict (here: Mentis answered
    # after the model's next turn).
    given = " ".join(str(m.get("content")) for b in fakes.sent for m in b["messages"])
    assert "on what emerged at step 2" in given or '"about_step": 2' in given
    assert all(t["function"]["name"] != "organization_context" for b in fakes.sent for t in b.get("tools") or [])
    assert inv["steps"][3]["data"]["reason"] == "table_not_in_source"
    known = inv["steps"][0]["data"]["context"]
    assert known["answer"] and known["sources"] and "classified as" in known["question"]
    assert inv["result"]["verdict"]["confidence"] == 0.9  # the verdict after the enrichment
    q1, q2, q3 = fakes.mentis.mentis_questions
    assert "a.ferri" in q1
    assert "emerged from the logs" in q2 and "ip:" in q2  # the sign-in addresses found by the query
    assert "whole picture" in q3 and "What the logs show" in q3

    draft, final = fakes.sent[0], fakes.sent[1]
    assert "Mentis" not in draft["messages"][-1]["content"]  # the first reading is the model's alone
    final_text = final["messages"][-1]["content"]
    assert "organization's knowledge base" in final_text
    instructions = final["messages"][0]["content"]
    assert "[1], [2]" in instructions and "never ask what this knowledge already answers" in instructions  # cited
    assert "already uses this knowledge" not in draft["messages"][0]["content"]
    first = fakes.sent[2]["messages"]
    assert "Mentis" in first[-1]["content"]  # the screening starts from the classification and Mentis's answer
    assert "classified as" in q1 and "{" not in q1  # plain words, shown to the analyst as asked
    assert "SigninLogs" in first[0]["content"] and "Syslog" not in first[0]["content"]  # tables with data only
    assert "Guidance for this category" in first[-1]["content"] and "Switzerland" in first[-1]["content"]
    described = json.loads([m for m in fakes.sent[3]["messages"] if m["role"] == "tool"][0]["content"])
    assert {"name": "IPAddress", "type": "string"} in described["columns"]


async def test_questions_answered_and_reclassification(client, simulated):  # noqa: F811
    w = await _setup(client)
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    assert await engine.run_analysis(uuid.UUID(run_id), transport=Model("phishing_email", [])) == "succeeded"
    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    v = inv["result"]["verdict"]
    # The question the model left out is marked unverified: an analyst takes over.
    assert v["questions"] == [{"question": "Did the sign-in succeed?", "source": "classification", "by": None,
                               "status": "unverified", "answer": None, "steps": []}]
    assert v["needs_analyst"] and inv["review_state"] == "needs_analyst"
    assert v["category"] == "phishing_email" and v["initial_category"] == "identity_access"
    assert v["reclassification_reason"].startswith("The sign-in came from a link")
    assert next(x for x in inv["steps"] if x["kind"] == "triage")["data"]["category"] == "identity_access"
    assert (await client.get("/api/v1/alarms?view=needs_analyst")).json()["items"][0]["id"] == str(w["alarm"])


async def test_without_mentis_no_enrichment(client, simulated):  # noqa: F811
    w = await _setup(client)
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    assert await engine.run_analysis(uuid.UUID(run_id), transport=Model()) == "succeeded"
    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    assert [s["kind"] for s in inv["steps"]][0] == "triage"
    assert all(s["data"]["stage"] != "enrichment" for s in inv["steps"])
    v = inv["result"]["verdict"]
    assert v["confidence"] == 0.9 and v["check"]["retried"]  # sent back once by the check only: it names no entity
    # Without Mentis step 3 is the failed query (Firewall_CL, not in the source): it showed nothing, so the answer
    # does not cite it.
    assert inv["steps"][2]["status"] == "failed"
    assert v["questions"][0]["status"] == "confirmed" and v["questions"][0]["steps"] == []
    assert v["category"] == "identity_access" and v["reclassification_reason"] is None and not v["needs_analyst"]


async def test_automatic_investigation_for_new_alarms(client, simulated):  # noqa: F811
    w = await _setup(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    r = await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "automatic": {"enabled": True, "min_severity": "high", "max_iterations": 6, "kind": "investigation"}}})
    assert r.status_code == 200, r.text
    async with session_scope("platform") as db:
        await grouping.run(db)  # the scheduler groups new alarms before the automatic investigations
    async with session_scope("platform") as db:
        out = await queue_automatic(db)
    assert out["queued"] >= 1
    with owner_conn() as c:
        kinds = c.execute("SELECT kind, trigger FROM ai_runs WHERE alarm_id = %s", (w["alarm"],)).fetchall()
    assert kinds == [("investigation", "automatic")]


def test_recommendations_are_a_list():
    from app.investigation.agent import journal_text, recommendation_list
    assert recommendation_list(["Revoke sessions", " ", "Reset the password"]) == ["Revoke sessions", "Reset the password"]
    assert recommendation_list("Revoke sessions and reset the password.") == ["Revoke sessions and reset the password."]
    assert recommendation_list(None) == []
    text = journal_text({"verdict": {"summary": "S", "recommendations": ["A", "B"]}})
    assert text.endswith("- A\n- B")


def test_mentis_is_asked_in_the_tenants_language():
    from types import SimpleNamespace

    from app.investigation import mentis_questions
    alarm = SimpleNamespace(title="Unsigned binary on OSL-EHR02")
    entities = [SimpleNamespace(type="host", value="OSL-EHR02")]
    triage = {"category": "malware_execution", "hypothesis": "Possibile malware."}
    it = mentis_questions.classification(alarm, entities, triage, "Ospedale San Luca", "it")
    assert it.startswith("Allarme di Ospedale San Luca") and "esecuzione di malware" in it and "host OSL-EHR02" in it
    assert mentis_questions.classification(alarm, [], triage, "OSL", "en").startswith("Alarm of OSL")
    assert "sono emersi dai log" in mentis_questions.enrichment("OSL", {"ip": ["1.2.3.4"]}, "it")


async def test_the_investigation_writes_in_the_analysts_language(client, simulated):  # noqa: F811
    w = await _setup(client, mentis=True)
    with owner_conn() as c:  # the tenant writes in English; this analyst chose Italian
        c.execute("UPDATE users SET language = 'it' WHERE email = 'admin@acme.test'")
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    fakes = Model()
    assert await engine.run_analysis(uuid.UUID(run_id), transport=fakes) == "succeeded"
    assert "Write in Italian" in fakes.sent[0]["messages"][0]["content"]
    q1 = fakes.mentis.mentis_questions[0]
    assert q1.startswith("Allarme di Banca Orizzonte")  # Mentis is asked in Italian too


def test_what_the_analyst_writes_decides_the_language():
    from app.ai import language
    assert language.of_question("Ci sono altri accessi dell'account a.ferri nelle ultime 24 ore?") == "it"
    assert language.of_question("Did a.ferri sign in from other hosts in the last 24 hours?") == "en"


async def test_a_follow_up_is_answered_in_the_language_it_is_written_in(client, simulated):  # noqa: F811
    w = await _setup(client, mentis=True)
    with owner_conn() as c:  # an Italian profile who writes in English
        c.execute("UPDATE users SET language = 'it' WHERE email = 'admin@acme.test'")
    first = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    assert await engine.run_analysis(uuid.UUID(first), transport=Model()) == "succeeded"
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations",
                          json={"request": "Did a.ferri sign in from other hosts in the last 24 hours?"})
    fakes = Model()
    assert await engine.run_analysis(uuid.UUID(r.json()["id"]), transport=fakes) == "succeeded"
    assert "Write in English" in json.dumps(fakes.sent[0]["messages"])
    # The request goes to Mentis too: what the organization knows about it reaches the model.
    asked = fakes.mentis.mentis_questions[0]
    assert "Did a.ferri sign in from other hosts" in asked and "Banca Orizzonte" in asked
    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    request = [s for s in inv["steps"] if s["kind"] == "context" and s["data"].get("request")]
    assert len(request) == 1 and request[0]["status"] == "ok" and not request[0]["data"]["final"]
    given = json.dumps([b["messages"] for b in fakes.sent])
    assert "on the analyst's request" in given or '\\"request\\": true' in given


class LateVerdict(Model):
    """A model that proposes its verdict only when forced: the draft goes to Mentis on the closing turn."""

    async def handle_async_request(self, request):
        if request.url.host != "llm.local":
            return await super().handle_async_request(request)
        body = json.loads(request.content)
        if (body.get("tool_choice") or {}).get("function", {}).get("name") == "propose_verdict" or _triage(body):
            return await super().handle_async_request(request)
        self.sent.append(body)
        self.turns = getattr(self, "turns", 0) + 1
        name, args = ("query_source", {"query": "SigninLogs\n| project IPAddress, UserPrincipalName\n| take 20",
                                       "purpose": "Recent sign-ins"}) if self.turns == 1 \
            else ("describe_table", {"table": "SigninLogs"})
        msg = {"role": "assistant", "content": None, "tool_calls": [{"id": f"l{len(self.sent)}", "type": "function",
               "function": {"name": name, "arguments": json.dumps(args)}}]}
        return httpx.Response(200, json={"choices": [{"message": msg}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}})


async def test_a_verdict_through_mentis_on_the_closing_turn_gets_one_more(client, simulated):  # noqa: F811
    w = await _setup(client, mentis=True)
    assert await source_schema.refresh(w["k"], transport=Fakes().sim) == "ok"
    o = (await client.get("/api/v1/ai/settings")).json()
    queries = {"allowed_tables": [], "max_window_hours": 72, "max_rows": 1000, "max_queries": 1, "screening": False}
    assert (await client.patch("/api/v1/ai/settings", json={"version": o["version"],
                                                            "sections": {"queries": queries}})).status_code == 200
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    assert await engine.run_analysis(uuid.UUID(run_id), transport=LateVerdict()) == "succeeded"
    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    assert [s["kind"] for s in inv["steps"]][-2:] == ["context", "verdict"]  # through Mentis, then final


async def test_a_consultation_left_running_ends_with_its_run(client, simulated):  # noqa: F811
    """A step still waiting for Mentis when its run ends (stopped, worker lost) ends as failed, with the reason."""
    from app.ai import run_control
    w = await _setup(client, mentis=True)
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    with owner_conn() as c:
        c.execute("INSERT INTO investigation_steps (id, tenant_id, run_id, alarm_id, seq, kind, status, data, version) "
                  "VALUES (gen_random_uuid(), %s, %s, %s, 1, 'context', 'running', '{\"question\": \"q\"}', 1)",
                  (w["tid"], run_id, w["alarm"]))
    async with session_scope("tenant", w["tid"]) as db:
        await run_control.end_running_steps(db, uuid.UUID(run_id), "stopped")
        await db.commit()
    with owner_conn() as c:
        row = c.execute("SELECT status, data->>'error_code', data->>'question' FROM investigation_steps "
                        "WHERE run_id = %s", (run_id,)).fetchone()
    assert row == ("failed", "stopped", "q")


class BusyMentis(MentisFakes):
    """A Mentis that refuses the first question for too many requests, and numbers its sources its own way."""

    def __init__(self):
        super().__init__()
        self.refused = 0

    async def handle_async_request(self, request):
        if request.url.path.endswith("/api/v1/chats") and not self.refused:
            self.refused += 1
            return httpx.Response(429, json={"detail": "slow down"})
        if request.url.path.endswith("/chats/c1/messages/m1"):
            return httpx.Response(200, json={"id": "m1", "status": "ok", "content": "Owner: Imaging team [7].",
                                             "citations": [{"n": 7, "document": "Assets.xlsx", "page": "2"}]})
        return await super().handle_async_request(request)


async def test_mentis_one_question_at_a_time_waits_out_a_refusal_and_sources_start_at_one(client, simulated,  # noqa: F811
                                                                                          monkeypatch):
    from app.investigation import agent
    monkeypatch.setattr(agent, "MENTIS_BACKOFF_S", 0)
    w = await _setup(client, mentis=True)
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    fakes = Model()
    fakes.mentis = BusyMentis()
    assert await engine.run_analysis(uuid.UUID(run_id), transport=fakes) == "succeeded"
    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    known = inv["steps"][0]["data"]["context"]
    assert fakes.mentis.refused == 1 and known["answer"] == "Owner: Imaging team [1]."  # asked again, renumbered
    assert known["sources"] == ["[1] Assets.xlsx (p. 2)"]
    assert inv["result"]["verdict"]["sources"][0] == "[1] Assets.xlsx (p. 2)"  # one numbering for the whole run


class Stubborn(Fakes):
    """A model that sends a query the source cannot run, twice, then concludes."""

    async def handle_async_request(self, request):
        if request.url.host != "llm.local":
            return await super().handle_async_request(request)
        body = json.loads(request.content)
        if triage := _triage(body):
            return triage
        self.sent.append(body)
        n = len(self.sent)
        name, args = ("query_source", {"query": "SigninLogs | mv-expand x",
                                       "purpose": "History"}) if n <= 2 else ("propose_verdict", {
            "outcome": "benign", "confidence": 0.5, "summary": "s", "evidence": [], "category": "identity_access",
            "severity": {"value": "low", "reason": "r"}, "events": [], "source_update": {"comment": "c"}})
        msg = {"role": "assistant", "content": None, "tool_calls": [{"id": f"s{n}", "type": "function",
               "function": {"name": name, "arguments": json.dumps(args)}}]}
        return httpx.Response(200, json={"choices": [{"message": msg}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}})


async def test_a_failed_query_says_why_and_a_table_failing_twice_is_left_alone(client, simulated):  # noqa: F811
    w = await _setup(client)
    assert await source_schema.refresh(w["k"], transport=Fakes().sim) == "ok"
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    fakes = Stubborn()
    assert await engine.run_analysis(uuid.UUID(run_id), transport=fakes) == "succeeded"
    results = [json.loads(m["content"]) for m in fakes.sent[-1]["messages"] if m["role"] == "tool"]
    first, second = results[0], results[1]
    assert first["status"] == "failed" and "Simulated KQL subset" in first["message"]  # the source's own reason
    assert "never send it again unchanged" in first["note"] and "failed twice" in second["note"]


def test_superseded_verdict_drafts_are_reduced_and_the_latest_kept():
    """A verdict sent back is proposed again whole: the earlier drafts no longer fill the model's context."""
    from app.investigation.agent import retire_drafts

    def draft(n: int) -> dict:
        return {"role": "assistant", "content": None, "tool_calls": [
            {"id": f"v{n}", "name": "propose_verdict", "arguments": {"summary": f"Draft {n}. " + "x" * 2000,
                                                                      "evidence": ["e"] * 20}}]}
    query = {"role": "assistant", "content": None,
             "tool_calls": [{"id": "q", "name": "query_source", "arguments": {"query": "SigninLogs"}}]}
    messages = [{"role": "system", "content": "Instructions."}, query, draft(1), draft(2), draft(3)]
    retire_drafts(messages)
    args = [m["tool_calls"][0]["arguments"] for m in messages[2:]]
    assert args[0] == {"superseded": True, "summary": ("Draft 1. " + "x" * 2000)[:300]}
    assert args[1]["superseded"] and len(args[1]["summary"]) == 300
    assert args[2]["evidence"] == ["e"] * 20 and "superseded" not in args[2]  # the latest is kept whole
    assert messages[1]["tool_calls"][0]["arguments"] == {"query": "SigninLogs"}  # other calls untouched


def test_the_prompt_insists_on_the_source_query_language():
    """A small model wrote SQL for Sentinel: the instructions say the source has its own language, and only that."""
    from app.investigation.agent import _prompt

    limits = {"allowed_tables": [], "max_window_hours": 72, "max_rows": 100, "max_queries": 10}
    text = _prompt("it", "Org", "Microsoft Sentinel", "kql", limits, ["query_source"])
    assert "Its query language is KQL" in text and "must be written in KQL" in text
    assert "Do not write queries in SQL or in any other query language" in text
    splunk = _prompt("it", "Org", "Splunk", "spl", limits, ["query_source"])
    assert "must be written in SPL" in splunk and "KQL" not in splunk


async def test_the_passages_of_the_sources_are_kept_for_the_analyst_with_one_numbering(client, simulated):  # noqa: F811
    w = await _setup(client, mentis=True)
    url = f"/api/v1/alarms/{w['alarm']}/investigations"
    first = (await client.post(url)).json()["id"]
    fakes = Model()
    assert await engine.run_analysis(uuid.UUID(first), transport=fakes) == "succeeded"
    inv = (await client.get(url)).json()[0]
    playbook = {"n": 1, "document": "Playbook.pdf", "version": None, "page": "3", "heading": None,
                "passages": ["Call the IT contact on duty."]}
    assert inv["steps"][0]["data"]["context"]["citations"] == [playbook]
    assert [s["data"]["citations"] for s in inv["steps"] if s["kind"] == "context"] == [[playbook], [playbook]]
    # The model reads the answers and the names of their sources, as before; not the passages.
    assert "Call the IT contact on duty." not in json.dumps([b["messages"] for b in fakes.sent])

    # A follow-up that cites another document: it does not take the number of the first one.
    follow = await client.post(url, json={"request": "Who owns the host?"})
    assert follow.status_code in (201, 202), follow.text
    again = Model()
    again.mentis = BusyMentis()
    again.mentis.refused = 1
    assert await engine.run_analysis(uuid.UUID(follow.json()["id"]), transport=again) == "succeeded"
    run = (await client.get(url)).json()[0]
    asked = next(s["data"] for s in run["steps"] if s["kind"] == "context")
    assert asked["answer"] == "Owner: Imaging team [2]." and asked["sources"] == ["[2] Assets.xlsx (p. 2)"]
    assert run["result"]["verdict"]["sources"] == ["[1] Playbook.pdf (p. 3)", "[2] Assets.xlsx (p. 2)"]


def test_the_page_of_a_source_as_mentis_names_it():
    from app.investigation.agent import _numbered
    assert _numbered({"document": "P.pdf", "page": "Page 4", "heading": "3.2 Isolation"}, 1) == "[1] P.pdf (3.2 Isolation, p. 4)"
    assert _numbered({"document": "A.xlsx", "page": "Sheet Hosts", "heading": "Sheet Hosts"}, 2) == "[2] A.xlsx (Sheet Hosts)"


async def test_a_failed_follow_up_takes_nothing_away_from_the_verdict(client, simulated, monkeypatch):  # noqa: F811
    from app.ai.engine import AnalysisFailed
    from app.investigation import agent

    w = await _setup(client)
    url = f"/api/v1/alarms/{w['alarm']}/investigations"
    first = (await client.post(url)).json()["id"]
    assert await engine.run_analysis(uuid.UUID(first), transport=Model()) == "succeeded"
    before = (await client.get(url)).json()[0]
    state = before["review_state"]
    counted = (await client.get("/api/v1/alarms/counts")).json()

    async def limit(self):
        raise AnalysisFailed("ai_limit_hourly", "Hourly analysis limit reached.")

    ask = {"request": "Any failed sign-ins?"}
    with monkeypatch.context() as m:
        m.setattr(agent.InvestigationRunner, "check_limits", limit)
        failed = (await client.post(url, json=ask)).json()["id"]
        assert await engine.run_analysis(uuid.UUID(failed), transport=Model()) == "failed"
    runs = (await client.get(url)).json()
    assert runs[0]["error_code"] == "ai_limit_hourly" and runs[0]["question"] == ask["request"]
    assert runs[0]["review_state"] is None and runs[1]["review_state"] == state
    # The queue still shows the verdict, and the counters did not move.
    row = (await client.get("/api/v1/alarms?view=open")).json()["items"][0]
    assert (row.get("ai") or row.get("investigation"))["review_state"] == state
    assert (await client.get("/api/v1/alarms/counts")).json() == counted

    # The request sent again is answered once, and the new verdict takes the place of the earlier one.
    again = (await client.post(url, json=ask)).json()["id"]
    assert await engine.run_analysis(uuid.UUID(again), transport=Model()) == "succeeded"
    latest = (await client.get(url)).json()[0]
    assert [q["question"] for q in latest["result"]["verdict"]["questions"]].count(ask["request"]) == 1
    old = await client.post(f"{url}/{first}/approve", json={"version": before["version"], "comment": "x"})
    assert old.json()["error"]["code"] == "investigation_superseded"


async def test_a_follow_up_goes_on_when_its_language_cannot_be_identified(client, simulated, monkeypatch):  # noqa: F811
    from app.ai import language

    w = await _setup(client)
    url = f"/api/v1/alarms/{w['alarm']}/investigations"
    first = (await client.post(url)).json()["id"]
    assert await engine.run_analysis(uuid.UUID(first), transport=Model()) == "succeeded"

    def full(*_):
        raise OSError(28, "No space left on device")

    logged = []
    monkeypatch.setattr(language, "of_question", full)
    monkeypatch.setattr(engine, "emit_error", lambda name, exc, **kw: logged.append((name, type(exc).__name__)))
    again = (await client.post(url, json={"request": "Fai analisi login falliti"})).json()["id"]
    assert await engine.run_analysis(uuid.UUID(again), transport=Model()) == "succeeded"
    assert logged == [("ai.language.failed", "OSError")]


def test_the_language_model_fits_the_workers_temporary_space():
    """py3langid unpacks its model in /tmp, which is a small tmpfs in the worker: room for it with a margin."""
    import lzma
    import re
    from pathlib import Path

    import yaml
    from py3langid.langid import MODEL_DIR, MODEL_FILE

    with lzma.open(MODEL_DIR / MODEL_FILE) as f:
        size = sum(len(chunk) for chunk in iter(lambda: f.read(1 << 20), b""))
    compose = yaml.safe_load((Path(__file__).parents[2] / "docker-compose.yml").read_text())
    given = re.search(r"NEXUM_WORKER_TMP_SIZE:-(\d+)m", compose["services"]["worker"]["tmpfs"][0])
    assert int(given[1]) * 1024 * 1024 > size * 1.5


async def test_the_verdict_is_approved_after_a_follow_up_was_lost(client, simulated):  # noqa: F811
    w = await _setup(client)
    url = f"/api/v1/alarms/{w['alarm']}/investigations"
    first = (await client.post(url)).json()["id"]
    assert await engine.run_analysis(uuid.UUID(first), transport=Model()) == "succeeded"
    lost = (await client.post(url, json={"request": "Any failed sign-ins?"})).json()["id"]
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET status = 'failed', error_code = 'x', review_state = 'needs_analyst' WHERE id = %s", (lost,))
    run = (await client.get(url)).json()[1]
    r = await client.post(f"{url}/{first}/approve", json={"version": run["version"], "comment": "Done"})
    assert r.status_code == 204, r.text
    runs = (await client.get(url)).json()
    assert runs[1]["review_state"] == "approved" and runs[0]["review_state"] is None  # nothing left waiting
