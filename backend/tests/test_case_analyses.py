"""Every alarm of a case investigated before the case's verdict (app.cases.analyses; docs/DESIGN.md, *A case: every alarm
investigated*)."""

import json
import uuid

import httpx
import pytest

from app import cli
from app.ai import engine, run_control, runs
from app.cases import analyses, case_runs, chains, left_out
from app.cases.membership import take_out
from app.core.db import session_scope
from app.investigation import review
from app.models import Alarm, Case
from tests.conftest import owner_conn, sign_in
from tests.test_ai import _provider
from tests.test_case_grouping import _alarm, _case, _group, _row, _set, _world
from tests.test_investigation import Fakes, _triage, simulated  # noqa: F401  (fixture)

H = {"X-Nexum-Client": "web"}


class Agent(Fakes):
    """A model that concludes at once, and links nothing: what each run was given is kept, by the alarm's title."""

    def __init__(self):
        super().__init__()
        self.given: dict[str, dict] = {}
        self.classified: list[dict] = []  # what each classification was asked with
        self.sent_back: list[str] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != "llm.local":
            return await super().handle_async_request(request)
        body = json.loads(request.content)
        if triage := _triage(body):
            if body["tools"][0]["function"]["name"] == "classify_alarm":
                text = body["messages"][1]["content"].split("\n", 1)[1]
                self.classified.append(json.JSONDecoder().raw_decode(text)[0])  # a rejection's reason follows
                self.sent_back += [m["content"] for m in body["messages"] if m["role"] == "tool"]
            return triage
        self.sent_back += [m["content"] for m in body["messages"] if m["role"] == "tool"]
        context = json.loads(body["messages"][1]["content"].split("\n", 1)[1])
        said = [m["content"] for m in body["messages"][2:] if m["role"] == "user"]
        # The case's verdict apart from the alarm's own: both may be on the same alarm.
        of_case = any(x.startswith("The alarms of the case") for x in said)
        self.given.setdefault("case" if of_case else context["title"], {
            "alarm": context["title"],
            "candidates": [c["title"] for c in (context.get("chain_candidates") or {}).get("alarms", [])],
            "analyses": next((json.loads(x.split(":\n", 1)[1]) for x in said
                              if x.startswith("The alarms of the case")), [])})
        args = {"outcome": "true_positive_malicious", "confidence": 0.85, "summary": f"About {context['title']}.",
                "analysis": "In order.", "category": "identity_access", "severity": {"value": "high", "reason": "r"},
                "evidence": [{"finding": f"Seen for {context['title']}", "steps": [1]}],
                "events": [{"title": "Sign-in", "status": "confirmed", "steps": [1]}],
                "questions": [{"question": "Did the sign-in succeed?", "status": "confirmed", "answer": "Yes."}],
                "source_update": {"comment": "Nexum: true positive.", "tags": []},
                "chain": {"role": None, "alarms": [], "left_out": []}}
        msg = {"role": "assistant", "content": None, "tool_calls": [{"id": "v", "type": "function", "function": {
            "name": "propose_verdict", "arguments": json.dumps(args)}}]}
        return httpx.Response(200, json={"choices": [{"message": msg}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}})


async def _settings(client, **correlation):
    pid = await _provider(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    r = await client.patch("/api/v1/ai/settings", headers=H, json={"version": t["version"], "sections": {
        "provider": {"provider_id": pid}, "correlation": {**t["effective"]["correlation"], **correlation}}})
    assert r.status_code == 200, r.text
    if "case_analyses" in correlation:
        await _analyses(client, correlation["case_analyses"])


async def _analyses(client, limit: int) -> None:
    """On the Guardrails page, where it is changed."""
    page = (await client.get("/api/v1/guardrails")).json()
    r = await client.patch("/api/v1/guardrails/case_analyses", headers=H, json={"version": page["version"], "value": limit})
    assert r.status_code == 200, r.text


def _same(alarm, other):
    """`other` is the same detection on the same entities as `alarm`: one analysis for both."""
    _set(other, rule_name=_row(alarm, "rule_name"))
    with owner_conn() as c:
        c.execute("DELETE FROM alarm_entities WHERE alarm_id = %s", (other,))
        c.execute("INSERT INTO alarm_entities (tenant_id, alarm_id, type, value) "
                  "SELECT tenant_id, %s, type, value FROM alarm_entities WHERE alarm_id = %s", (other, alarm))


async def _mixed(client, **correlation):
    """A case led by an impossible travel, with another alarm like it, two inbox rules and a ransomware."""
    w = _world()
    _set(w["alarm"], title="Travel", rule_name="Travel", mitre_tactics=["InitialAccess"])
    out = {"Travel": w["alarm"]}
    for title, hours, tactic, entity in (("Travel again", -0.1, "InitialAccess", {"account": "a.ferri"}),
                                         ("Rule", -0.2, "Persistence", {"account": "a.ferri"}),
                                         ("Rule again", -0.3, "Persistence", {"account": "a.ferri"}),
                                         ("Ransomware", -0.4, "Impact", {"host": "BO-WS-0114"})):
        out[title] = _alarm(w, title, hours_ago=hours, **entity)
        _set(out[title], rule_name=title, mitre_tactics=[tactic])
    _set(out["Ransomware"], severity="critical")
    _same(out["Travel"], out["Travel again"])
    _same(out["Rule"], out["Rule again"])
    await _group()
    case_id = _row(w["alarm"], "case_id")
    assert _case(case_id, "main_alarm_id") == w["alarm"] and _case(case_id, "alarm_count") == 5
    await sign_in(client, "admin@acme.test")
    await _settings(client, **correlation)
    return w, out, case_id


def _runs(where="true"):
    with owner_conn() as c:
        cur = c.execute("SELECT r.*, a.title FROM ai_runs r JOIN alarms a ON a.id = r.alarm_id "  # noqa: S608
                        f"WHERE {where} ORDER BY r.created_at")
        return [dict(zip([d.name for d in cur.description], row, strict=True)) for row in cur.fetchall()]


async def _start(client, alarm):
    """The investigation of the alarm's case."""
    r = await client.post(f"/api/v1/cases/{_row(alarm, 'case_id')}/investigations")
    assert r.status_code == 201, r.text
    return uuid.UUID(r.json()["id"])


async def test_each_threat_of_a_case_is_investigated_then_the_case(client, simulated):  # noqa: F811
    w, a, case_id = await _mixed(client)
    agent = Agent()
    lead = await _start(client, a["Travel"])
    assert await engine.run_analysis(lead, transport=agent) == "waiting"
    parts = _runs("r.trigger = 'case'")
    # One for the lead, one for the two rules, one for the ransomware; none for the alarm like the lead.
    assert sorted(p["title"] for p in parts) == ["Ransomware", "Rule", "Travel"] and all(p["case_run_id"] == lead for p in parts)
    assert await engine.run_analysis(lead, transport=agent) == "waiting" and len(_runs("r.trigger = 'case'")) == 3

    page = (await client.get(f"/api/v1/alarms/{a['Travel']}/investigations")).json()[0]
    assert page["id"] == str(lead) and page["status"] == "queued"  # the case's, not the lead's own
    assert [x["status"] for x in page["analyses"]] == ["queued"] * 3
    for p in parts:
        assert await engine.run_analysis(p["id"], transport=agent) == "succeeded"
    assert agent.given["Rule"] == {"alarm": "Rule", "candidates": ["Rule again"], "analyses": []}  # its own group and no others
    assert agent.given["Ransomware"]["candidates"] == []
    assert {p["review_state"] for p in _runs("r.trigger = 'case'")} == {"in_case"}
    assert _row(a["Rule"], "case_id") == case_id  # a part proposes nothing for the case

    assert await engine.run_analysis(lead, transport=agent) == "succeeded"
    given = agent.given["case"]
    # The verdict is about the most serious threat, which leads the case; the story is that of all of them, in time order.
    assert given["alarm"] == "Ransomware" and _case(case_id, "main_alarm_id") == a["Ransomware"]
    assert sorted(given["candidates"]) == ["Rule", "Rule again", "Travel", "Travel again"]
    travel, rule, ransomware = given["analyses"]
    assert rule["title"] == "Rule" and rule["summary"] == "About Rule." and rule["key"].startswith("ALARM-")
    assert [x["title"] for x in rule["with"]] == ["Rule again"] and travel["title"] == "Travel"
    assert ransomware["main"] and "main" not in rule
    assert (await client.get(f"/api/v1/alarms/{a['Travel']}/investigations")).json()[0]["review_state"] == "in_case"
    page = (await client.get(f"/api/v1/alarms/{a['Ransomware']}/investigations")).json()[0]
    assert page["id"] == str(lead)
    steps = [s for s in page["steps"] if s["kind"] == "analysis"]
    # Read before the classification, which is the case's: one, that says what each alarm is.
    assert [s["seq"] for s in steps] == [x["step"] for x in given["analyses"]] == [1, 2, 3]
    assert next(s["seq"] for s in page["steps"] if s["kind"] == "triage") == 4
    told = [c["case_analyses"]["alarms"] for c in agent.classified if "case_analyses" in c]
    assert [x["title"] for x in told[0]] == ["Travel", "Rule", "Ransomware"] and "key" not in told[0][0]
    # The classification lists every alarm of the case, whatever the model writes: with no reason given, what the alarm's
    # own investigation concluded.
    lines = next(s for s in page["steps"] if s["kind"] == "triage")["data"]["alarms"]
    assert [x["title"] for x in lines] == ["Ransomware", "Travel", "Rule"]
    assert lines[0]["main"] and lines[0]["why"] == "About Ransomware." and lines[1]["outcome"] == "true_positive_malicious"
    assert lines[2]["why"] == "About Rule." and lines[2]["with"] == [_row(a["Rule again"], "external_ref")]
    # The model named none of them: the classification and the summary were sent back, once each.
    refs = [_row(a["Rule"], "external_ref"), _row(a["Travel"], "external_ref")]
    assert len(told) == 2
    assert any('"missing"' in x and "classify_alarm" in x and all(r in x for r in refs)
               for x in agent.sent_back)
    assert any("The same summary" in x and all(r in x for r in refs) for x in agent.sent_back)
    assert page["review_state"] == "awaiting"

    # Started again: the verdicts there are stand, nothing is repeated.
    again = await _start(client, a["Ransomware"])
    assert await engine.run_analysis(again, transport=Agent()) == "succeeded"
    assert len(_runs("r.trigger = 'case'")) == 3


async def test_the_page_lists_every_alarm_of_the_case_whatever_is_analysed_now(client, simulated):  # noqa: F811
    w, a, case_id = await _mixed(client)
    ref = {k: _row(v, "external_ref") for k, v in a.items()}

    async def lines(run_id):
        page = (await client.get(f"/api/v1/cases/{case_id}/investigations")).json()
        run = next(r for r in page if r["id"] == str(run_id))
        return {x["title"]: (x["status"], x["kept"], x["with"]) for x in run["analyses"]}
    alike = {"Travel": [ref["Travel again"]], "Rule": [ref["Rule again"]], "Ransomware": []}
    first = await _start(client, a["Travel"])
    await engine.run_analysis(first, transport=Agent())
    assert await lines(first) == {k: ("queued", False, v) for k, v in alike.items()}
    for p in _runs("r.trigger = 'case'"):
        await engine.run_analysis(p["id"], transport=Agent())
    await engine.run_analysis(first, transport=Agent())
    done = await lines(first)
    assert done == {k: ("succeeded", False, v) for k, v in alike.items()}
    # The verdict made again: nothing to analyse, and the page still says which alarms there are and what is known of each.
    again = await _start(client, a["Travel"])
    with owner_conn() as c:  # planned, and taken by a worker
        c.execute("UPDATE ai_runs SET case_analyses = 0, status = 'running', started_at = now() WHERE id = %s", (again,))
    kept = {k: ("succeeded", True, v) for k, v in alike.items()}
    assert await lines(again) == kept
    # An alarm that joins meanwhile is not known to it.
    late = _alarm(w, "Export", hours_ago=-0.5, account="a.ferri")
    _set(late, mitre_tactics=["Exfiltration"])
    await _group()
    assert _row(late, "case_id") == case_id and await lines(again) == kept
    # One whose analysis was rejected or never made is assessed by the case's investigation itself.
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET review_state = 'rejected' WHERE alarm_id = %s AND trigger = 'case'", (a["Rule"],))
        c.execute("UPDATE ai_runs SET status = 'queued', started_at = NULL, case_analyses = NULL WHERE id = %s", (again,))
    assert await lines(again) == {}  # not planned yet
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET status = 'running', started_at = now(), case_analyses = 0 WHERE id = %s", (again,))
    now = await lines(again)
    assert now["Rule"] == ("here", False, [ref["Rule again"]]) and now["Travel"] == kept["Travel"] and now["Export"][0] == "here"


async def test_the_verdict_of_an_alarm_that_leaves_the_case_is_its_own_to_decide(client, simulated):  # noqa: F811
    w, a, case_id = await _mixed(client)
    lead = await _start(client, a["Travel"])
    await engine.run_analysis(lead, transport=Agent())
    [part] = _runs("r.trigger = 'case' AND a.title = 'Ransomware'")
    assert await engine.run_analysis(part["id"], transport=Agent()) == "succeeded"
    url = f"/api/v1/alarms/{a['Ransomware']}/investigations"
    r = await client.post(f"{url}/{part['id']}/approve", json={"version": (await client.get(url)).json()[0]["version"]})
    assert r.status_code == 409  # in the case: decided there
    async with session_scope("tenant", w["tid"]) as db:
        await take_out(db, await db.get(Case, case_id), await db.get(Alarm, a["Ransomware"]), by="Ana")
        await db.commit()
    run = (await client.get(url)).json()[0]
    assert run["review_state"] == "awaiting"
    r = await client.post(f"{url}/{part['id']}/approve", json={"version": run["version"]})
    assert r.status_code == 204, r.text


async def test_an_analysis_that_fails_or_is_stopped_does_not_hold_the_case(client, simulated):  # noqa: F811
    w, a, case_id = await _mixed(client)
    lead = await _start(client, a["Travel"])
    await engine.run_analysis(lead, transport=Agent())
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET status = 'failed', error_code = 'internal_error', finished_at = now() "
                  "WHERE trigger = 'case'")
    agent = Agent()
    assert await engine.run_analysis(lead, transport=agent) == "succeeded"
    assert agent.given["Travel"]["analyses"] == [] and len(agent.given["Travel"]["candidates"]) == 4


async def test_stopping_the_case_stops_its_analyses(client, simulated):  # noqa: F811
    w, a, case_id = await _mixed(client)
    lead = await _start(client, a["Travel"])
    await engine.run_analysis(lead, transport=Agent())
    r = await client.post(f"/api/v1/alarms/{a['Travel']}/investigations/{lead}/stop")
    assert r.status_code < 300, r.text
    assert {(x["status"], x["error_code"], x["review_state"]) for x in _runs()} == {("failed", "stopped", None)}


async def test_the_limit_takes_the_most_severe_first_and_zero_turns_it_off(client, simulated):  # noqa: F811
    w, a, case_id = await _mixed(client, case_analyses=1)
    lead = await _start(client, a["Travel"])
    assert await engine.run_analysis(lead, transport=Agent()) == "waiting"
    assert [x["title"] for x in _runs("r.trigger = 'case'")] == ["Travel", "Ransomware"]  # the lead's own is not counted
    with owner_conn() as c:
        assert c.execute("SELECT count(*) FROM guardrail_events WHERE guardrail = 'case_analyses'").fetchone()[0] == 1
        c.execute("DELETE FROM ai_runs")
    await _analyses(client, 0)
    lead = await _start(client, a["Travel"])
    assert await engine.run_analysis(lead, transport=Agent()) == "succeeded" and len(_runs()) == 1


async def test_an_alarm_that_joins_later_is_the_only_one_analysed(client, simulated):  # noqa: F811
    w, a, case_id = await _mixed(client)
    lead = await _start(client, a["Travel"])
    await engine.run_analysis(lead, transport=Agent())
    for p in _runs("r.trigger = 'case'"):
        await engine.run_analysis(p["id"], transport=Agent())
    await engine.run_analysis(lead, transport=Agent())
    late = _alarm(w, "Export", hours_ago=-0.5, account="a.ferri")
    _set(late, mitre_tactics=["Exfiltration"])
    await _group()
    assert _row(late, "case_id") == case_id
    new = uuid.uuid4()
    with owner_conn() as c:  # the follow-up Nexum makes for it (app.cases.case_runs)
        c.execute("INSERT INTO ai_runs (id, tenant_id, organization_id, alarm_id, mode, trigger, status, kind, question, "
                  "investigation_id, case_id, requested_label, input_tokens, output_tokens) SELECT %s, tenant_id, "
                  "organization_id, alarm_id, mode, 'automatic', 'queued', kind, 'New alarms', investigation_id, case_id, "
                  "'automatic', 0, 0 FROM ai_runs WHERE id = %s", (new, lead))
    agent = Agent()
    assert await engine.run_analysis(new, transport=agent) == "waiting"
    [part] = _runs(f"r.case_run_id = '{new}'")
    assert part["title"] == "Export"
    await engine.run_analysis(part["id"], transport=agent)
    assert await engine.run_analysis(new, transport=agent) == "succeeded"
    assert [x["title"] for x in agent.given["case"]["analyses"]] == ["Export"]  # the others are among its earlier steps


async def test_the_last_analysis_hands_the_case_over(client, simulated, monkeypatch):  # noqa: F811
    w, a, case_id = await _mixed(client)
    lead = await _start(client, a["Travel"])
    handed = []

    async def enqueue(run_id):
        handed.append(run_id)
    monkeypatch.setattr(runs, "enqueue", enqueue)
    await engine.run_analysis(lead, transport=Agent())
    first, second, last = _runs("r.trigger = 'case'")
    assert set(handed) == {first["id"], second["id"], last["id"]}
    await engine.run_analysis(first["id"], transport=Agent())
    await engine.run_analysis(second["id"], transport=Agent())
    assert lead not in handed
    await engine.run_analysis(last["id"], transport=Agent())
    assert handed[-1] == lead and analyses.TRIGGER == "case"


async def test_every_alarm_of_a_case_is_done_again_when_asked(client, simulated):  # noqa: F811
    w, a, case_id = await _mixed(client)
    lead = await _start(client, a["Travel"])
    await engine.run_analysis(lead, transport=Agent())
    for p in _runs("r.trigger = 'case'"):
        await engine.run_analysis(p["id"], transport=Agent())
    await engine.run_analysis(lead, transport=Agent())
    r = await client.post(f"/api/v1/cases/{_row(a['Ransomware'], 'case_id')}/investigations", json={"whole_case": True})
    assert r.status_code == 201, r.text
    again = uuid.UUID(r.json()["id"])
    parts = _runs(f"r.case_run_id = '{again}'")
    assert sorted(p["title"] for p in parts) == ["Ransomware", "Rule", "Travel"]  # though each has a verdict
    assert await engine.run_analysis(again, transport=Agent()) == "waiting"


async def _one_threat(client):
    """A case of one threat: two brute force alarms on one server, the first one already investigated on its own."""
    w = _world()
    _set(w["alarm"], title="Brute force", rule_name="Brute force", mitre_tactics=["CredentialAccess"])
    second = _alarm(w, "Brute force again", hours_ago=-0.1, account="a.ferri")
    _set(second, mitre_tactics=["CredentialAccess"])
    _same(w["alarm"], second)
    await sign_in(client, "admin@acme.test")
    await _settings(client)
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")
    assert r.status_code == 201, r.text
    own = uuid.UUID(r.json()["id"])
    assert await engine.run_analysis(own, transport=Agent()) == "succeeded"
    await _group()
    assert _row(w["alarm"], "case_id") == _row(second, "case_id") is not None
    return w["alarm"], second, own


async def test_a_case_of_one_threat_goes_on_from_the_investigation_there_is(client, simulated):  # noqa: F811
    first, _, own = await _one_threat(client)
    agent = Agent()
    run = await _start(client, first)
    assert await engine.run_analysis(run, transport=agent) == "succeeded"
    assert not _runs("r.trigger = 'case'")  # nothing is investigated again
    (given,) = agent.given["case"]["analyses"]
    assert given["main"] and given["summary"] == "About Brute force."
    assert [x["title"] for x in given["with"]] == ["Brute force again"]
    assert _runs(f"r.id = '{run}'")[0]["of_case"]
    page = next(x for x in (await client.get(f"/api/v1/alarms/{first}/investigations")).json() if x["id"] == str(run))
    assert [(x["run_id"], x["kept"]) for x in page["analyses"]] == [(str(own), True)]


async def test_a_case_of_one_threat_is_investigated_from_the_beginning_when_asked(client, simulated):  # noqa: F811
    first, _, _ = await _one_threat(client)
    r = await client.post(f"/api/v1/cases/{_row(first, 'case_id')}/investigations", json={"whole_case": True})
    assert r.status_code == 201, r.text
    assert [p["title"] for p in _runs(f"r.case_run_id = '{r.json()['id']}'")] == ["Brute force"]


async def test_a_case_of_one_threat_without_a_verdict_is_one_investigation(client, simulated):  # noqa: F811
    w = _world()
    _set(w["alarm"], title="Brute force", rule_name="Brute force", mitre_tactics=["CredentialAccess"])
    second = _alarm(w, "Brute force again", hours_ago=-0.1, account="a.ferri")
    _set(second, mitre_tactics=["CredentialAccess"])
    _same(w["alarm"], second)
    await _group()
    await sign_in(client, "admin@acme.test")
    await _settings(client)
    agent = Agent()
    run = await _start(client, w["alarm"])

    async def line():
        (x,) = (await client.get(f"/api/v1/cases/{_row(w['alarm'], 'case_id')}/investigations")).json()[0]["analyses"]
        return x["run_id"], x["alarm_id"], x["status"], x["with_ids"]

    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET status = 'running', started_at = now(), case_analyses = 0 WHERE id = %s", (run,))
    assert await line() == (None, str(w["alarm"]), "here", [str(second)])
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET status = 'queued', started_at = NULL WHERE id = %s", (run,))
    assert await engine.run_analysis(run, transport=agent) == "succeeded"
    assert await line() == (None, str(w["alarm"]), "here", [str(second)])  # the page says with which one it was assessed
    assert "case" not in agent.given and not _runs(f"r.id = '{run}'")[0]["of_case"] and not _runs("r.trigger = 'case'")


async def test_the_console_stops_every_investigation(client, simulated, capsys):  # noqa: F811
    w, a, case_id = await _mixed(client)
    lead = await _start(client, a["Travel"])
    await engine.run_analysis(lead, transport=Agent())
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET status = 'running' WHERE id = (SELECT min(id::text)::uuid FROM ai_runs "
                  "WHERE trigger = 'case')")
    assert await cli.stop_analyses() == 0 and "3 queued, 1 running" in capsys.readouterr().out
    [going] = _runs("r.status <> 'failed'")
    assert await run_control.stop_requested(going["id"]) == "console"
    assert {(x["error_code"], x["review_state"]) for x in _runs("r.status = 'failed'")} == {("stopped", None)}


async def _left_out(client, automatic: bool):
    """The case of `_mixed` approved with nothing linked; its rules are one account's, the ransomware of another host."""
    w, a, case_id = await _mixed(client)
    _set(a["Rule again"], rule_name="Rule again", mitre_tactics=["Exfiltration"])  # an investigation of its own
    if automatic:
        t = (await client.get("/api/v1/ai/settings")).json()
        assert (await client.patch("/api/v1/ai/settings", headers=H, json={"version": t["version"], "sections": {
            "automatic": {**t["effective"]["automatic"], "enabled": True, "min_severity": "low"}}})).status_code == 200
    lead = await _start(client, a["Travel"])
    await engine.run_analysis(lead, transport=Agent())
    for p in _runs("r.trigger = 'case'"):
        await engine.run_analysis(p["id"], transport=Agent())
    assert await engine.run_analysis(lead, transport=Agent()) == "succeeded"
    url = f"/api/v1/alarms/{a['Ransomware']}/investigations"
    kase = (await client.get(f"/api/v1/cases/{case_id}")).json()  # what the page warns with
    [shown] = [x for x in kase["alarms"] if x["title"] == "Travel"]
    assert shown["investigation"]["outcome"] == "true_positive_malicious"
    r = await client.post(f"{url}/{lead}/approve", json={"version": (await client.get(url)).json()[0]["version"]})
    assert r.status_code == 204, r.text
    return w, a, case_id


async def test_attacks_left_out_together_become_a_case(client, simulated, monkeypatch):  # noqa: F811
    handed = []

    async def enqueue(run_id):
        handed.append(run_id)
    monkeypatch.setattr(runs, "enqueue", enqueue)
    w, a, case_id = await _left_out(client, automatic=True)
    new = _row(a["Rule"], "case_id")
    assert new and new != case_id and {_row(a[x], "case_id") for x in ("Rule again", "Travel", "Travel again")} == {new}
    assert _case(new, "alarm_count") == 4 and _case(new, "status") == "to_verify" and _case(new, "main_alarm_id") == a["Travel"]
    states = {x["title"]: x["review_state"] for x in _runs("r.trigger = 'case'")}
    assert states == {"Travel": "awaiting", "Rule": "in_case", "Rule again": "in_case",
                      "Ransomware": "in_case"}  # the new lead's stands meanwhile; the ransomware's is the case's, approved
    [verdict] = _runs(f"r.trigger = 'automatic' AND a.case_id = '{new}'")  # its verdict starts, from what is known
    assert verdict["question"] is None and verdict["id"] in handed
    agent = Agent()
    assert await engine.run_analysis(verdict["id"], transport=agent) == "succeeded"
    assert list(agent.given) == ["case"] and len(agent.given["case"]["analyses"]) == 3
    assert agent.given["case"]["alarm"] == "Travel"  # as severe as the others: the verdict stays with the first


async def test_where_nothing_starts_on_its_own_the_new_case_waits_for_the_analyst(client, simulated):  # noqa: F811
    w, a, case_id = await _left_out(client, automatic=False)
    new = _row(a["Rule"], "case_id")
    assert new and _row(a["Travel"], "case_id") == new and not _runs("r.trigger = 'automatic'")
    states = {x["title"]: x["review_state"] for x in _runs("r.trigger = 'case'")}
    assert (states["Travel"], states["Rule"], states["Rule again"]) == ("awaiting", "in_case", "in_case")  # the lead's own


class Mixed(Agent):
    """The same, with the outcome and severity given for some alarms."""

    def __init__(self, **found):
        super().__init__()
        self.found = found

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        response = await super().handle_async_request(request)
        if request.url.host != "llm.local" or b"propose_verdict" not in response.content:
            return response
        title = json.loads(json.loads(request.content)["messages"][1]["content"].split("\n", 1)[1])["title"]
        data = response.json()
        call = data["choices"][0]["message"]["tool_calls"][0]["function"]
        outcome, severity = self.found.get(title.replace(" ", "_"), ("true_positive_malicious", "high"))
        call["arguments"] = json.dumps({**json.loads(call["arguments"]), "outcome": outcome,
                                        "severity": {"value": severity, "reason": "r"}})
        return httpx.Response(200, json=data)


async def _verdict_of(client, a, **found):
    lead = await _start(client, a["Travel"])
    await engine.run_analysis(lead, transport=Mixed(**found))
    for p in _runs("r.trigger = 'case'"):
        await engine.run_analysis(p["id"], transport=Mixed(**found))
    agent = Mixed(**found)
    assert await engine.run_analysis(lead, transport=agent) == "succeeded"
    return lead, agent.given["case"]["alarm"]


async def test_the_verdict_is_about_an_attack_before_what_is_more_severe_but_legitimate(client, simulated):  # noqa: F811
    w, a, case_id = await _mixed(client)
    lead, about = await _verdict_of(client, a, Travel=("benign", "low"), Ransomware=("benign", "critical"),
                                    Rule=("true_positive_malicious", "medium"))
    assert about == "Rule" and _case(case_id, "main_alarm_id") == a["Rule"]


async def test_the_severity_that_counts_is_the_one_the_investigations_give(client, simulated):  # noqa: F811
    """Not the alarm's own: a brute force came in as medium, the beacon and the audit as low, and they are critical."""
    w, a, case_id = await _mixed(client)
    _set(a["Ransomware"], severity="high")
    _set(a["Rule"], severity="low")
    attack = "true_positive_malicious"
    _, about = await _verdict_of(client, a, Travel=(attack, "medium"), Ransomware=(attack, "medium"), Rule=(attack, "critical"))
    assert about == "Rule" and _case(case_id, "main_alarm_id") == a["Rule"]


async def test_whoever_has_the_case_keeps_it_when_the_verdict_moves(client, simulated):  # noqa: F811
    w, a, case_id = await _mixed(client)
    assert (await client.post(f"/api/v1/alarms/{a['Travel']}/take")).status_code == 200
    _, about = await _verdict_of(client, a)
    assert about == "Ransomware" and _case(case_id, "main_alarm_id") == a["Ransomware"]
    assert _row(a["Ransomware"], "owner_id") == _row(a["Travel"], "owner_id") is not None
    assert _row(a["Ransomware"], "state") == _row(a["Travel"], "state") != "new"


async def test_the_verdict_can_be_kept_on_the_lead(client, simulated):  # noqa: F811
    w, a, case_id = await _mixed(client)
    url = "/api/v1/guardrails"
    version = (await client.get(url)).json()["version"]
    r = await client.patch(f"{url}/case_main_threat", json={"version": version, "active": False})
    assert r.status_code == 200, r.text
    assert (await _verdict_of(client, a))[1] == "Travel" and _case(case_id, "main_alarm_id") == a["Travel"]


async def test_a_sign_in_from_another_address_has_an_analysis_of_its_own(client, simulated):  # noqa: F811
    w = _world()
    _set(w["alarm"], title="Travel", rule_name="Travel", mitre_tactics=["InitialAccess"])
    other = _alarm(w, "Travel", hours_ago=-0.1, account="a.ferri", ip="193.40.29.117")
    same = _alarm(w, "Travel", hours_ago=-0.2, account="a.ferri", ip="185.220.101.4")
    for x in (other, same):
        _set(x, rule_name="Travel", mitre_tactics=["InitialAccess"])
    _same(w["alarm"], same)
    await _group()
    await sign_in(client, "admin@acme.test")
    await _settings(client)
    lead = await _start(client, w["alarm"])
    assert await engine.run_analysis(lead, transport=Agent()) == "waiting"
    assert {x["alarm_id"] for x in _runs("r.trigger = 'case'")} == {w["alarm"], other}


@pytest.mark.parametrize("ruled", [True, False])  # Sentinel gives no rule: its title is the detection
async def test_only_identical_alarms_share_an_analysis(client, simulated, ruled):  # noqa: F811
    """The same detection on the same entities, however they are written. Another detection of the same tactic, or the same one
    on another host, is an alarm of its own."""
    w = _world()
    _set(w["alarm"], title="Travel", rule_name="Travel", mitre_tactics=["InitialAccess"])
    download = _alarm(w, "Download", hours_ago=-0.1, account="a.ferri", host="BO-WS-0114")
    upload = _alarm(w, "Upload", hours_ago=-0.2, account="a.ferri", host="BO-WS-0114")
    again = _alarm(w, "Download", hours_ago=-0.3, account="BANCA\\a.ferri", host="bo-ws-0114.corp.local")
    elsewhere = _alarm(w, "Download", hours_ago=-0.4, account="a.ferri", host="BO-WS-0200")
    for x, rule in ((download, "Download"), (upload, "Upload"), (again, "Download"), (elsewhere, "Download")):
        _set(x, rule_name=rule if ruled else None, mitre_tactics=["Exfiltration"])
    await _group()
    await sign_in(client, "admin@acme.test")
    await _settings(client)
    lead = await _start(client, w["alarm"])
    assert await engine.run_analysis(lead, transport=Agent()) == "waiting"
    assert {x["alarm_id"] for x in _runs("r.trigger = 'case'")} == {w["alarm"], download, upload, elsewhere}


async def test_a_merged_case_gets_a_new_verdict_and_holds_the_old_one(client, simulated, monkeypatch):  # noqa: F811
    handed = []

    async def enqueue(run_id):
        handed.append(run_id)
    w, a, case_id = await _mixed(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    assert (await client.patch("/api/v1/ai/settings", headers=H, json={"version": t["version"], "sections": {
        "automatic": {**t["effective"]["automatic"], "enabled": True, "min_severity": "low"}}})).status_code == 200
    await _verdict_of(client, a)
    x, y = _alarm(w, "Rogue", hours_ago=1, account="m.rossi"), _alarm(w, "Leak", hours_ago=0.5, account="m.rossi")
    await _group()
    other = _row(x, "case_id")
    assert other and _row(y, "case_id") == other
    with owner_conn() as c:
        c.execute("DELETE FROM ai_runs WHERE status = 'queued'")
        mode = c.execute("SELECT mode FROM ai_runs LIMIT 1").fetchone()[0]
        c.execute("INSERT INTO ai_runs (id, tenant_id, organization_id, alarm_id, mode, trigger, status, kind, requested_label, "
                  "input_tokens, output_tokens, investigation_id, review_state, result) SELECT %s, tenant_id, "
                  "organization_id, id, %s, 'manual', 'succeeded', 'investigation', 'Ana', 0, 0, %s, "
                  "'awaiting', '{}' FROM alarms WHERE id = %s", (old := uuid.uuid4(), mode, old, x))
    monkeypatch.setattr(runs, "enqueue", enqueue)
    r = await client.post(f"/api/v1/cases/{case_id}/merge", json={
        "other_id": str(other), "version": _case(case_id, "version"), "other_version": _case(other, "version")})
    assert r.status_code == 200, r.text
    assert [z["review_state"] for z in _runs("a.title = 'Rogue'")] == ["in_case"]
    [new] = _runs("r.status = 'queued'")
    assert handed == [new["id"]] and new["question"] is None and new["alarm_id"] == a["Ransomware"]


async def test_the_verdict_stays_with_the_lead_when_nothing_is_an_attack(client, simulated):  # noqa: F811
    w, a, case_id = await _mixed(client)
    lead, about = await _verdict_of(client, a, Travel=("benign", "low"), Ransomware=("benign", "critical"),
                                    Rule=("benign", "low"))
    assert about == "Travel" and _case(case_id, "main_alarm_id") == a["Travel"]
    assert [x["of_case"] for x in _runs("r.trigger <> 'case'")] == [True]


async def test_a_rejected_verdict_is_made_again_where_it_is(client, simulated):  # noqa: F811
    w, a, case_id = await _mixed(client)
    benign = {"Travel": ("benign", "low"), "Ransomware": ("benign", "low"), "Rule": ("benign", "low")}
    lead, _ = await _verdict_of(client, a, **benign)
    url = f"/api/v1/alarms/{a['Travel']}/investigations"
    r = await client.post(f"{url}/{lead}/reject", json={"version": (await client.get(url)).json()[0]["version"],
                                                        "reason": "Look at the sign-ins of the week.",
                                                        "investigate_again": True})
    assert r.status_code < 300, r.text
    [new] = _runs("r.trigger <> 'case' AND r.status = 'queued'")
    agent = Mixed(**benign)
    assert await engine.run_analysis(new["id"], transport=agent) == "succeeded"
    [new] = _runs(f"r.id = '{new['id']}'")
    assert new["title"] == "Travel" and new["of_case"] and len(_runs("r.trigger = 'case'")) == 3


async def test_attacks_left_out_that_share_nothing_stay_apart(client, simulated):  # noqa: F811
    w, a, case_id = await _mixed(client)  # alike rules: one investigation, two alarms of one account
    with owner_conn() as c:
        c.execute("UPDATE alarm_entities SET value = 'b.neri' WHERE alarm_id = %s",
                  (a["Rule"],))
    async with session_scope("tenant", w["tid"]) as db:
        rows = [await db.get(Alarm, a["Rule"]), await db.get(Alarm, a["Ransomware"])]
        assert await left_out.regroup(db, await db.get(Case, case_id), rows, None) == []


class Unlike(Mixed):
    """The investigation of the first travel says that the other one is something else."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        response = await super().handle_async_request(request)
        if request.url.host != "llm.local" or b"propose_verdict" not in response.content:
            return response
        context = json.loads(json.loads(request.content)["messages"][1]["content"].split("\n", 1)[1])
        offered = (context.get("chain_candidates") or {}).get("alarms", [])
        if context["title"] != "Travel":  # the earliest of the two, investigated for both
            return response
        data = response.json()
        call = data["choices"][0]["message"]["tool_calls"][0]["function"]
        call["arguments"] = json.dumps({**json.loads(call["arguments"]), "chain": {"role": None, "alarms": [], "left_out": [
            {"key": c["key"], "reason": "Another device."} for c in offered if c["title"] == "Travel again"]}})
        return httpx.Response(200, json=data)


async def test_an_alarm_found_to_be_something_else_is_investigated_before_the_verdict(client, simulated):  # noqa: F811
    w, a, case_id = await _mixed(client)
    found = {"Travel": ("benign", "low"), "Travel_again": ("true_positive_malicious", "critical"),
             "Rule": ("benign", "low"), "Ransomware": ("benign", "low")}
    lead = await _start(client, a["Travel"])
    assert await engine.run_analysis(lead, transport=Unlike(**found)) == "waiting"
    first = _runs(f"r.case_run_id = '{lead}'")
    assert "Travel again" not in {p["title"] for p in first}  # guessed to be the same as the other travel
    for p in first:
        assert await engine.run_analysis(p["id"], transport=Unlike(**found)) == "succeeded"
    # The guess was wrong: that alarm has its own analysis, and the case waits for it.
    assert await engine.run_analysis(lead, transport=Unlike(**found)) == "waiting"
    (own,) = [p for p in _runs(f"r.case_run_id = '{lead}'") if p["id"] not in {x["id"] for x in first}]
    assert own["title"] == "Travel again" and _runs(f"r.id = '{lead}'")[0]["case_analyses"] == len(first) + 1
    page = next(x for x in (await client.get(f"/api/v1/alarms/{a['Travel']}/investigations")).json() if x["id"] == str(lead))
    assert {x["title"]: x["status"] for x in page["analyses"]}["Travel again"] == "queued"
    assert await engine.run_analysis(own["id"], transport=Unlike(**found)) == "succeeded"
    agent = Unlike(**found)
    assert await engine.run_analysis(lead, transport=agent) == "succeeded"
    given = {x["title"]: x for x in agent.given["case"]["analyses"]}
    it = given["Travel again"]
    assert it["main"] and it["evidence"] == ["Seen for Travel again"]  # the attack is not lost
    assert it["unlike"][0]["reason"] == "Another device." and not given["Travel"].get("with")
    assert _case(case_id, "main_alarm_id") == a["Travel again"]
    of = (await client.get(f"/api/v1/alarms/{a['Travel again']}/investigations")).json()
    page = next(x for x in of if x["id"] == str(lead))
    assert {x["title"] for x in page["analyses"]} >= {"Travel", "Travel again"}


async def test_an_alarm_found_to_be_something_else_whose_analysis_fails_does_not_hold_the_case(client, simulated):  # noqa: F811
    w, a, _ = await _mixed(client)
    lead = await _start(client, a["Travel"])
    await engine.run_analysis(lead, transport=Unlike())
    first = _runs(f"r.case_run_id = '{lead}'")
    for p in first:
        await engine.run_analysis(p["id"], transport=Unlike())
    assert await engine.run_analysis(lead, transport=Unlike()) == "waiting"
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET status = 'failed', finished_at = now() "
                  "WHERE case_run_id = %s AND status = 'queued'", (lead,))
    assert await engine.run_analysis(lead, transport=Unlike()) == "succeeded"  # tried once
    assert len(_runs(f"r.case_run_id = '{lead}'")) == len(first) + 1


async def test_two_alarms_of_a_case_with_a_verdict_each_count_each_by_its_own(client, simulated):  # noqa: F811
    first, second, own = await _one_threat(client)
    r = await client.post(f"/api/v1/alarms/{second}/investigations")
    assert r.status_code == 201, r.text
    assert await engine.run_analysis(uuid.UUID(r.json()["id"]), transport=Agent()) == "succeeded"
    agent = Agent()
    run = await _start(client, first)
    assert await engine.run_analysis(run, transport=agent) == "succeeded"
    assert not _runs("r.trigger = 'case'")  # nothing is investigated again
    assert {x["title"] for x in agent.given["case"]["analyses"]} == {"Brute force", "Brute force again"}
    page = next(x for x in (await client.get(f"/api/v1/alarms/{first}/investigations")).json() if x["id"] == str(run))
    assert {x["run_id"] for x in page["analyses"]} == {str(own), r.json()["id"]}


async def test_a_run_stopped_while_it_waits_still_lists_the_analyses_it_had(client, simulated):  # noqa: F811
    """What was assessed with another alarm is not shown as never analysed."""
    w, a, case_id = await _mixed(client)
    lead = await _start(client, a["Travel"])
    await engine.run_analysis(lead, transport=Agent())
    for p in _runs("r.trigger = 'case'"):
        await engine.run_analysis(p["id"], transport=Agent())
    await engine.run_analysis(lead, transport=Agent())
    before = (await client.get(f"/api/v1/cases/{case_id}/investigations")).json()[0]["analyses"]
    late = _alarm(w, "Export", hours_ago=-0.5, account="a.ferri")
    _set(late, mitre_tactics=["Exfiltration"])
    await _group()
    run = (await client.post(f"/api/v1/cases/{case_id}/investigations", json={})).json()
    await engine.run_analysis(run["id"], transport=Agent())
    assert (await client.post(f"/api/v1/alarms/{run['alarm_id']}/investigations/{run['id']}/stop")).status_code < 300
    after = {x["alarm_id"]: x for x in (await client.get(f"/api/v1/cases/{case_id}/investigations")).json()[0]["analyses"]}
    assert after.pop(str(late))["error_code"] == "stopped"
    assert {k: (x["run_id"], x["with"], x["kept"]) for k, x in after.items()} \
        == {x["alarm_id"]: (x["run_id"], x["with"], True) for x in before}
    # Another run, later, changes nothing of what this one had.
    again = (await client.post(f"/api/v1/cases/{case_id}/investigations", json={})).json()
    await engine.run_analysis(again["id"], transport=Agent())
    await engine.run_analysis(_runs(f"r.case_run_id = '{again['id']}'")[0]["id"], transport=Agent())
    runs_ = (await client.get(f"/api/v1/cases/{case_id}/investigations")).json()
    late_ = [x for x in next(r for r in runs_ if r["id"] == run["id"])["analyses"] if x["alarm_id"] == str(late)]
    assert [x["error_code"] for x in late_] == ["stopped"]


async def _marked(client, case_id) -> set[str]:
    page = (await client.get(f"/api/v1/cases/{case_id}")).json()
    closing = await client.post("/api/v1/cases/not-analysed", json={"case_ids": [str(case_id)]})
    marked = {x["title"] for x in page["alarms"] if x["not_analysed"]}
    assert len(closing.json()["refs"]) == len(marked)  # the window that closes the case by hand says the same
    return marked


async def _finished(client, a, agent=Agent):
    lead = await _start(client, a["Travel"])
    await engine.run_analysis(lead, transport=agent())
    for p in _runs("r.trigger = 'case'"):
        await engine.run_analysis(p["id"], transport=agent())
    assert await engine.run_analysis(lead, transport=agent()) == "succeeded"
    return lead


async def _approve(client, case_id, **body):
    main = _case(case_id, "main_alarm_id")
    run = (await client.get(f"/api/v1/cases/{case_id}/investigations")).json()[0]
    url = f"/api/v1/alarms/{main}/investigations/{run['id']}/approve"
    return await client.post(url, json={"version": run["version"], **body})


async def test_an_alarm_the_investigation_linked_is_not_closed_unsaid(client, simulated):  # noqa: F811
    w, a, case_id = await _mixed(client)
    lead = await _finished(client, a)
    assert await _marked(client, case_id) == set()  # each had an investigation, those like another one with it
    scan = _alarm(w, "Port scan", hours_ago=-0.5, host="BO-SQL01")
    _set(scan, rule_name="Port scan", mitre_tactics=["Discovery"])
    like = _alarm(w, "Ransomware", hours_ago=-0.6, host="BO-WS-0114")  # as one that was investigated
    _set(like, rule_name="Ransomware", mitre_tactics=["Impact"])
    async with session_scope("tenant", w["tid"]) as db:
        await chains.propose(db, _case(case_id, "main_alarm_id"), {"chain": {"alarms": [
            {"alarm_id": str(scan)}, {"alarm_id": str(like)}]}})
        await db.commit()
    assert _row(scan, "case_id") == _row(like, "case_id") == case_id
    assert await _marked(client, case_id) == {"Port scan"}

    # The server refuses what the page did not say; nothing is decided meanwhile.
    chosen = {"case_alarms": [str(x) for x in (scan, like, *a.values())]}
    r = await _approve(client, case_id, **chosen)
    assert r.status_code == 409 and r.json()["error"]["code"] == "alarms_not_settled"
    assert r.json()["error"]["details"] == {"not_analysed": [str(scan)], "different": []}
    assert _runs(f"r.id = '{lead}'")[0]["review_state"] == "awaiting" and _row(scan, "state") == "new"
    # Taken out of the case, there is nothing to say.
    again = await _start(client, _case(case_id, "main_alarm_id"))
    assert await engine.run_analysis(again, transport=Agent()) == "waiting"
    [part] = _runs(f"r.case_run_id = '{again}'")
    assert part["title"] == "Port scan"  # the case analysed again is about it
    await engine.run_analysis(part["id"], transport=Agent())
    assert await engine.run_analysis(again, transport=Agent()) == "succeeded"
    assert await _marked(client, case_id) == set()
    assert (await _approve(client, case_id, **chosen)).status_code == 204
    assert _row(scan, "state") == "closed"


async def test_over_the_limit_or_with_a_failed_analysis_an_alarm_is_not_closed_unsaid(client, simulated):  # noqa: F811
    w, a, case_id = await _mixed(client, case_analyses=1)
    await _finished(client, a)
    assert await _marked(client, case_id) == {"Rule", "Rule again"}  # the limit left them out
    chosen = {"case_alarms": [str(x) for x in a.values()]}
    assert (await _approve(client, case_id, **chosen)).status_code == 409
    r = await _approve(client, case_id, **chosen, acknowledge_alarms=True)
    assert r.status_code == 204, r.text
    assert {_row(x, "state") for x in a.values()} == {"closed"}
    with owner_conn() as c:
        [(changes,)] = c.execute("SELECT changes FROM audit_log WHERE action = 'investigation.verdict.approved'").fetchall()
    assert set(changes["closed_not_analysed"]) == {str(a["Rule"]), str(a["Rule again"])}


async def test_a_failed_analysis_is_an_alarm_nobody_analysed(client, simulated):  # noqa: F811
    w, a, case_id = await _mixed(client)
    lead = await _start(client, a["Travel"])
    await engine.run_analysis(lead, transport=Agent())
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET status = 'failed', error_code = 'internal_error', finished_at = now() "
                  "WHERE trigger = 'case'")
    assert await engine.run_analysis(lead, transport=Agent()) == "succeeded"
    assert await _marked(client, case_id) == {"Rule", "Rule again", "Ransomware"}  # the case's own is about the lead


async def test_an_alarm_found_to_be_something_else_is_not_closed_unsaid(client, simulated):  # noqa: F811
    w, a, case_id = await _mixed(client)
    await _finished(client, a)
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET result = jsonb_set(result, '{verdict,outcome}', 'null') "
                  "WHERE trigger = 'case' AND alarm_id = %s",
                  (a["Rule"],))
    page = (await client.get(f"/api/v1/cases/{case_id}")).json()
    found = {x["title"]: x["found"] for x in page["alarms"]}
    assert found["Rule"] == {"outcome": None} and found["Ransomware"] is None  # the verdict of the case is about this one
    chosen = {"case_alarms": [str(x) for x in a.values()]}
    r = await _approve(client, case_id, **chosen)
    assert r.status_code == 409 and set(r.json()["error"]["details"]["different"]) == {str(a["Rule"]), str(a["Rule again"])}
    out = {"case_alarms": [str(a[x]) for x in ("Travel", "Travel again")],
           "case_alarms_out": [str(a[x]) for x in ("Rule", "Rule again")]}
    assert (await _approve(client, case_id, **out)).status_code == 204  # taken out of the case: nothing to say


async def test_the_policy_never_approves_a_case_with_an_alarm_nobody_analysed(client, simulated):  # noqa: F811
    w, a, case_id = await _mixed(client, case_analyses=1)
    lead = await _finished(client, a)
    main = _case(case_id, "main_alarm_id")
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET result = jsonb_set(result, '{verdict,outcome}', '\"benign\"')")
    t = (await client.get("/api/v1/ai/settings")).json()
    r = await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "approval": {**t["effective"]["approval"], "source_updates": "automatic", "auto_min_confidence": 50},
        "guardrails": {**t["effective"]["guardrails"], "auto_needs_data": False, "auto_needs_check": False}}})
    assert r.status_code == 200, r.text
    linked = [{"alarm_id": str(x)} for x in a.values() if x != main]

    async def approved(alarms) -> bool:
        verdict = {"outcome": "benign", "confidence": 0.95, "source_update": {"comment": "Benign."}, "chain": {"alarms": alarms}}
        async with session_scope("tenant", w["tid"]) as db:
            return await review.auto_approve(db, lead, main, verdict)

    assert await approved(linked) is False
    assert await approved([x for x in linked if x["alarm_id"] not in (str(a["Rule"]), str(a["Rule again"]))]) is True


async def test_what_is_closed_from_the_queue_says_what_nobody_analysed(client, simulated):  # noqa: F811
    w, a, case_id = await _mixed(client)
    lone = _alarm(w, "Lone", hours_ago=-0.7, account="z@x.test")
    ids = {"alarm_ids": [str(lone), str(a["Rule"])]}
    assert len((await client.post("/api/v1/alarms/not-analysed", json=ids)).json()["refs"]) == 2
    r = await client.post(f"/api/v1/alarms/{lone}/investigations")
    assert await engine.run_analysis(uuid.UUID(r.json()["id"]), transport=Agent()) == "succeeded"
    assert (await client.post("/api/v1/alarms/not-analysed", json=ids)).json()["refs"] == [_row(a["Rule"], "external_ref")]


@pytest.mark.parametrize("off", [{"grouping": False}, {"enabled": False}])
async def test_a_case_is_investigated_whole_where_alarms_are_not_grouped(client, simulated, off):  # noqa: F811
    w, a, case_id = await _mixed(client, **off)
    alone = _alarm(w, "Later", hours_ago=-0.5, account="a.ferri")  # shares the account: out of the case, never offered
    await _group()
    assert _row(alone, "case_id") is None
    lead, agent = await _start(client, w["alarm"]), Agent()
    assert await engine.run_analysis(lead, transport=agent) == "waiting"
    parts = _runs("r.trigger = 'case'")
    assert sorted(p["title"] for p in parts) == ["Ransomware", "Rule", "Travel"]  # one for each threat, as with the grouping
    for p in parts:
        assert await engine.run_analysis(p["id"], transport=agent) == "succeeded"
    assert agent.given["Rule"]["candidates"] == ["Rule again"]
    assert await engine.run_analysis(lead, transport=agent) == "succeeded"
    given = agent.given["case"]
    assert {given["alarm"], *given["candidates"]} == set(a)  # all of the case, and not "Later"
    assert len(given["analyses"]) == 3
    assert _case(case_id, "alarm_count") == 5


async def test_automatic_analysis_starts_a_case_where_alarms_are_not_grouped(client, simulated):  # noqa: F811
    w, _, case_id = await _mixed(client, grouping=False)

    async def requested():
        async with session_scope("tenant", w["tid"]) as db:
            run_id = await case_runs.request_assessment(db, await db.get(Case, case_id))
            await db.commit()
            return run_id

    assert await requested() is None  # automatic analysis is off
    t = (await client.get("/api/v1/ai/settings")).json()
    r = await client.patch("/api/v1/ai/settings", headers=H, json={"version": t["version"], "sections": {
        "automatic": {"enabled": True, "min_severity": "low"}}})
    assert r.status_code == 200, r.text
    assert await requested() is not None
