"""Duplicates (detected at import, closed with the approval, also on the source) and cases (the investigation links
the alarms of one threat among the candidates Nexum prepares; list by views, detail, detach)."""

import json
import uuid

import httpx
from simulator import engine as sim_engine
from simulator import state

from app.ai import engine
from app.cases import duplicates
from app.core.db import session_scope
from app.models import Connector
from app.sync import outbox
from tests.conftest import make_alarm, owner_conn, sign_in
from tests.test_ai import _provider, world
from tests.test_investigation import Fakes, _triage, simulated  # noqa: F401  (fixture)


def _entity(tid, alarm, typ, value):
    with owner_conn() as c:
        c.execute("INSERT INTO alarm_entities (tenant_id, alarm_id, type, value) VALUES (%s,%s,%s,%s)", (tid, alarm, typ, value))


def _set(alarm, **values):
    with owner_conn() as c:
        for k, v in values.items():
            c.execute(f"UPDATE alarms SET {k} = %s WHERE id = %s", (v, alarm))  # noqa: S608 - test helper, fixed keys


def _row(alarm, column):
    with owner_conn() as c:
        return c.execute(f"SELECT {column} FROM alarms WHERE id = %s", (alarm,)).fetchone()[0]  # noqa: S608


async def _detect(w, ids):
    async with session_scope("tenant", w["tid"]) as db:
        n = await duplicates.detect(db, await db.get(Connector, w["k"]), ids)
        await db.commit()
    return n


REST = (("host", "BO-WS-0114"), ("ip", "10.10.4.7"), ("ip", "185.220.101.4"))  # of the world's alarm, beside the account


async def test_duplicates_at_import(client):
    w = world()  # alarm with account a.ferri, host BO-WS-0114, a private and a public IP
    _set(w["alarm"], rule_name="Impossible travel")
    dup = make_alarm(w["tid"], w["bo"], w["k"], "Impossible travel again", minutes_ago=1)
    _set(dup, rule_name="Impossible travel")
    for typ, value in (("account", "A.Ferri@bancaorizzonte.it"), *REST):
        _entity(w["tid"], dup, typ, value)
    other_rule = make_alarm(w["tid"], w["bo"], w["k"], "Inbox rule")
    _entity(w["tid"], other_rule, "account", "a.ferri@bancaorizzonte.it")  # a different detection: not a duplicate
    private = make_alarm(w["tid"], w["bo"], w["k"], "Impossible travel 3")
    _set(private, rule_name="Impossible travel")
    _entity(w["tid"], private, "ip", "10.10.4.7")  # private: never joins
    assert await _detect(w, [dup, other_rule, private]) == 1
    assert _row(dup, "duplicate_of") == w["alarm"] and _row(dup, "state") == "in_series"  # handled with its series
    assert _row(other_rule, "duplicate_of") is None and _row(private, "duplicate_of") is None

    third = make_alarm(w["tid"], w["bo"], w["k"], "Impossible travel 4")
    _set(third, rule_name="Impossible travel")
    for typ, value in (("account", "a.ferri@bancaorizzonte.it"), *REST):
        _entity(w["tid"], third, typ, value)
    assert await _detect(w, [third]) == 1 and _row(third, "duplicate_of") == w["alarm"]  # the first of the series

    await sign_in(client, "admin@acme.test")
    # A series is one row: the occurrences are not rows of their own; the original counts them.
    queue = {i["id"]: i for i in (await client.get("/api/v1/alarms")).json()["items"]}
    assert str(dup) not in queue and str(third) not in queue and queue[str(w["alarm"])]["occurrences"] == 2
    assert (await client.get("/api/v1/alarms/counts")).json()["open"] == len(queue)
    _set(dup, external_ref="#4242")
    for number in ("#4242", "4242"):  # with or without the `#` it is shown with
        found = (await client.get("/api/v1/alarms", params={"q": number})).json()["items"]
        assert [i["id"] for i in found] == [str(w["alarm"])]  # an occurrence's reference finds its series
    detail = (await client.get(f"/api/v1/alarms/{w['alarm']}")).json()
    assert [o["id"] for o in detail["series"]] == [str(dup), str(third)] and detail["occurrences"] == 2
    page = (await client.get(f"/api/v1/alarms/{dup}")).json()
    assert page["duplicate"]["id"] == str(w["alarm"])
    # An occurrence follows the original's investigation; separated, it is an alarm of its own.
    r = await client.post(f"/api/v1/alarms/{dup}/investigations")
    assert r.status_code == 422 and r.json()["error"]["code"] == "alarm_is_duplicate"
    for path, body in (("take", None), ("state", {"version": page["version"], "state": "escalated"}),
                       ("close", {"version": page["version"], "outcome": "benign", "note": "x", "duplicate_of": None})):
        r = await client.post(f"/api/v1/alarms/{dup}/{path}", json=body)
        assert r.status_code == 422 and r.json()["error"]["code"] == "alarm_is_duplicate", path  # handled with its series
    r = await client.post(f"/api/v1/alarms/{dup}/separate", json={"version": page["version"]})
    assert r.status_code == 200 and r.json()["duplicate"] is None and r.json()["state"] == "new"
    assert str(dup) in {i["id"] for i in (await client.get("/api/v1/alarms")).json()["items"]}
    r = await client.post(f"/api/v1/alarms/{dup}/separate", json={"version": r.json()["version"]})
    assert r.status_code == 422 and r.json()["error"]["code"] == "not_a_duplicate"
    # Closing the series' first alarm closes its occurrences, as its duplicates.
    lead = (await client.get(f"/api/v1/alarms/{w['alarm']}")).json()
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/close", json={
        "version": lead["version"], "outcome": "benign", "note": "Travel confirmed.", "duplicate_of": None})
    assert r.status_code == 200, r.text
    assert _row(third, "state") == "closed" and _row(third, "outcome") == "duplicate"
    assert _row(dup, "state") == "new"  # separated before: not part of the series any more

    t = (await client.get("/api/v1/ai/settings")).json()
    r = await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "correlation": {"enabled": False, "window_hours": 24, "chains": True, "apply_verdict_to_case": True}}})
    assert r.status_code == 200, r.text
    off = make_alarm(w["tid"], w["bo"], w["k"], "Impossible travel 5")
    _set(off, rule_name="Impossible travel")
    _entity(w["tid"], off, "account", "a.ferri@bancaorizzonte.it")
    assert await _detect(w, [off]) == 0


class Agent(Fakes):
    """The simulator and a model that links the first chain candidate, after checking it was offered."""

    def __init__(self):
        super().__init__()
        self.offered: list[dict] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != "llm.local":
            return await super().handle_async_request(request)
        body = json.loads(request.content)
        if triage := _triage(body):
            return triage
        verdict = next(t for t in body["tools"] if t["function"]["name"] == "propose_verdict")
        assert "chain" in verdict["function"]["parameters"]["required"]
        context = json.loads(body["messages"][1]["content"].split("\n", 1)[1])
        self.offered = context["chain_candidates"]["alarms"]
        looked = [json.loads(m["content"]) for m in body["messages"] if m["role"] == "tool"]
        if not looked:  # what ties them: a link without its step is not accepted
            calls = [{"id": f"r{n}", "type": "function", "function": {"name": "related_alarms", "arguments": json.dumps(
                {"value": e["value"]})}} for n, e in enumerate(context["entities"])]
            said = {"role": "assistant", "content": None, "tool_calls": calls}
            return httpx.Response(200, json={"choices": [{"message": said}],
                                             "usage": {"prompt_tokens": 1, "completion_tokens": 1}})
        ties = [r["step"] for r in looked if r.get("alarms")]
        args = {"outcome": "true_positive_malicious", "confidence": 0.85, "summary": "Account takeover.",
                "analysis": "In order.", "evidence": [], "category": "identity_access",
                "severity": {"value": "high", "reason": "r"},
                "events": [{"title": "Sign-in", "status": "confirmed", "steps": [1, 2, 3]}],
                "questions": [{"question": "Did the sign-in succeed?", "status": "confirmed", "answer": "Yes."}],
                "source_update": {"comment": "Nexum: true positive.", "tags": ["nexum"]},
                "chain": {"role": "Initial access to the account.",
                          "alarms": [{"key": "ALARM-1", "role": "Persistence on the user's workstation.",
                                      "steps": ties},
                                     {"key": "ALARM-9", "role": "Unknown key: dropped."}]}}
        msg = {"role": "assistant", "content": None, "tool_calls": [{"id": "v", "type": "function", "function": {
            "name": "propose_verdict", "arguments": json.dumps(args)}}]}
        return httpx.Response(200, json={"choices": [{"message": msg}], "usage": {"prompt_tokens": 10,
                                                                                    "completion_tokens": 5}})


async def test_investigation_builds_the_case_and_approval_closes_duplicates(client, simulated):  # noqa: F811
    w = world()
    names = sorted(state.running().incidents("bo-sentinel", sim_engine.now()), key=lambda x: x[0].number)
    with owner_conn() as c:
        c.execute("UPDATE connectors SET simulated = true, config = config || '{\"workspace_name\": \"bo-sentinel\"}' "
                  "WHERE id = %s", (w["k"],))
    _set(w["alarm"], external_id=names[0][0].name, rule_name="Impossible travel", mitre_tactics=["InitialAccess"])
    step = make_alarm(w["tid"], w["bo"], w["k"], "Local admin account created on BO-WS-0114", external_id=names[1][0].name)
    _set(step, rule_name="Local admin", mitre_tactics=["Persistence"])
    _entity(w["tid"], step, "host", "BO-WS-0114.corp.local")
    _entity(w["tid"], step, "host", "BO-WS-0114")
    dup = make_alarm(w["tid"], w["bo"], w["k"], "Local admin again", external_id=names[2][0].name)
    _set(dup, rule_name="Local admin", duplicate_of=step)
    _entity(w["tid"], dup, "host", "BO-WS-0114")
    unrelated = make_alarm(w["tid"], w["bo"], w["k"], "Port scan")
    _entity(w["tid"], unrelated, "ip", "10.10.9.9")

    await sign_in(client, "admin@acme.test")
    pid = await _provider(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    r = await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "provider": {"provider_id": pid}}})
    assert r.status_code == 200, r.text

    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    agent = Agent()
    assert await engine.run_analysis(uuid.UUID(run_id), transport=agent) == "succeeded"
    assert [c["title"] for c in agent.offered] == ["Local admin account created on BO-WS-0114"]  # no dup, no private IP
    assert "alarm_id" not in agent.offered[0]

    case_id = _row(w["alarm"], "case_id")
    assert case_id and _row(step, "case_id") == case_id and _row(dup, "case_id") == case_id
    assert _row(unrelated, "case_id") is None
    assert _row(step, "case_role") == "Persistence on the user's workstation."
    # The chain is a proposal: the case and its alarms wait for the analyst's approval.
    assert _row(step, "case_status") == "to_verify" and _row(w["alarm"], "case_status") == "to_verify"

    listed = (await client.get("/api/v1/cases", params={"view": "awaiting"})).json()
    [case] = listed
    assert case["ref"].startswith("CASE-") and case["alarm_count"] == 2 and case["duplicate_count"] == 1
    assert case["subjects"] == ["a.ferri@bancaorizzonte.it", "BO-WS-0114"]
    assert case["title"] == "Alarms correlated on a.ferri@bancaorizzonte.it and BO-WS-0114"
    assert case["tactics"] == ["InitialAccess", "Persistence"] and case["main_alarm_id"] == str(w["alarm"])
    assert (await client.get("/api/v1/cases", params={"view": "mine"})).json() == []
    assert (await client.get("/api/v1/cases/counts")).json()["awaiting"] == 1
    detail = (await client.get(f"/api/v1/cases/{case_id}")).json()
    assert [a["ref"] for a in detail["alarms"] if a["duplicate_of"]] == [_row(dup, "external_ref")]
    host = next(e for e in detail["entities"] if e["value"] == "BO-WS-0114")
    assert sorted(host["alarms"]) == sorted([str(w["alarm"]), str(step)])  # by id: two sources can share a number
    assert host["duplicates"] == [str(dup)]
    queue = {i["id"]: i for i in (await client.get("/api/v1/alarms", params={"view": "awaiting"})).json()["items"]}
    assert not queue  # decided in the case: its verdict is in the list of the cases only
    listed = {i["id"]: i for i in (await client.get("/api/v1/alarms", params={"view": "all"})).json()["items"]}
    shown = listed[str(w["alarm"])]
    assert shown["case"]["ref"] == case["ref"] and shown["investigation"]["review_state"] == "in_case"

    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations/{inv['id']}/approve",
                          json={"version": inv["version"], "acknowledge_alarms": True})  # one was linked, not analysed
    assert r.status_code == 204, r.text
    assert _row(dup, "state") == "closed" and _row(dup, "outcome") == "duplicate"
    # The approval closes the case: its confirmed alarms, with the verdict's outcome, here and in the source.
    assert _row(step, "state") == _row(w["alarm"], "state") == "closed"
    assert _row(step, "outcome") == _row(w["alarm"], "outcome") == inv["result"]["verdict"]["outcome"]
    with owner_conn() as c:
        items = {a: (i, p) for i, a, p in c.execute("SELECT id, alarm_id, payload FROM outbox").fetchall()}
        assert c.execute("SELECT count(*) FROM audit_log WHERE action = 'alarm.duplicate.closed'").fetchone()[0] == 1
    assert set(items) == {w["alarm"], step, dup}
    # The same comment to both, with a first line that says which incidents it is about.
    head = f"**Nexum {case['ref']}** · {_row(w['alarm'], 'external_ref')}, {_row(step, 'external_ref')}"
    assert items[step][1]["comment"] == items[w["alarm"]][1]["comment"]
    assert items[step][1]["comment"].startswith(f"{head}\n\n")
    run = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    # The update of each alarm is listed; one that failed is sent again at the address of its own alarm.
    updates = {u["alarm_id"]: u for u in run["source_updates"]}
    assert {str(w["alarm"]), str(step)} <= set(updates) and updates[str(step)]["ref"] == _row(step, "external_ref")
    with owner_conn() as c:
        c.execute("UPDATE outbox SET status = 'dead', failed_at = now(), last_error_code = 'permission_denied' WHERE id = %s",
                  (items[step][0],))
    dead = next(u for u in (await client.get(f"/api/v1/cases/{case_id}/investigations")).json()[0]["source_updates"]
                if u["status"] == "dead")
    assert dead["alarm_id"] == str(step)
    r = await client.post(f"/api/v1/alarms/{dead['alarm_id']}/source-updates/{dead['id']}/resend",
                          json={"version": dead["version"]})
    assert r.status_code == 204, r.text
    sent = run["approved_update"]
    assert sent["head"] == head and head not in sent["comment"]
    # The approval confirmed the case and the alarm the verdict linked.
    assert _row(step, "case_status") == "confirmed" and _row(w["alarm"], "case_status") == "confirmed"
    detail = (await client.get(f"/api/v1/cases/{case_id}")).json()
    assert detail["status"] == "confirmed" and detail["to_verify"] == 0
    item_id, payload = items[dup]
    assert payload["close"].startswith("Duplicate of") and payload["labels"] == ["Duplicate"]
    assert await outbox.deliver(item_id, transport=Fakes()) == "sent"
    async with httpx.AsyncClient(transport=Fakes().sim, base_url="http://sim") as c:
        inc = (await c.get("/sentinel/management/subscriptions/s/resourceGroups/r/providers/Microsoft."
                           "OperationalInsights/workspaces/bo-sentinel/providers/Microsoft.SecurityInsights/incidents/"
                           f"{names[2][0].name}", params={"api-version": "2024-03-01"},
                           headers={"Authorization": "Bearer sim-token"})).json()
    assert inc["properties"]["status"] == "Closed" and inc["properties"]["classification"] == "Undetermined"

    out = (await client.post(f"/api/v1/cases/{case_id}/alarms/{step}/detach", json={"version": detail["version"]})).json()
    # Decided, it stays with one alarm: it is the record of the decision. With none, there is nothing left of it.
    assert out["status"] == "confirmed" and [a["id"] for a in out["alarms"] if not a["duplicate_of"]] == [str(w["alarm"])]
    out = (await client.post(f"/api/v1/cases/{case_id}/alarms/{w['alarm']}/detach", json={"version": out["version"]})).json()
    assert out == {"dissolved": True} and _row(w["alarm"], "case_id") is None and _row(dup, "case_id") is None
