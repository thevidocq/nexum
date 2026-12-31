"""Updates to the source: Sentinel comments and labels on the simulator, the outbox (approval in the same
transaction, delivery, retries, dead letter, send again, order per alarm) and the approval policy."""

import json
import uuid

import httpx
import pytest
from simulator import engine as sim_engine
from simulator import state

from app.ai import engine
from app.investigation.source_query import check_limits
from app.sync import outbox
from tests.conftest import case_as_lead, make_alarm, owner_conn, sign_in
from tests.test_ai import _provider, world
from tests.test_investigation import Fakes, _triage, simulated  # noqa: F401  (fixture)


def _verdict_model(outcome: str, confidence: float, request: str | None = None, reads: bool = True):
    """`reads`: a query on the source before the verdict."""
    def model(body: dict) -> dict:
        if reads and not any(m["role"] == "tool" for m in body["messages"]):
            call = {"id": "q0", "type": "function", "function": {"name": "query_source", "arguments": json.dumps(
                {"query": "SigninLogs | take 5", "purpose": "The sign-ins."})}}
            return {"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [call]}}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5}}
        msg = {"role": "assistant", "content": None, "tool_calls": [{"id": "c0", "type": "function", "function": {
            "name": "propose_verdict", "arguments": json.dumps({
                "outcome": outcome, "confidence": confidence, "summary": "Checked the sign-ins of a.ferri.", "evidence": [],
                "questions": [{"question": "Did the sign-in succeed?", "status": "ruled_out", "answer": "No."},
                              *([{"question": request, "status": "ruled_out", "answer": "None."}] if request else [])],
                "severity": {"value": "high", "reason": "r"},
                "events": [{"title": "Sign-in", "status": "confirmed", "steps": [1, 2, 3]}],
                "source_update": {"comment": f"Nexum: {outcome}."}})}}]}
        return {"choices": [{"message": msg}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}}
    return model


class Source(Fakes):
    """The simulator, a scripted model, and failures injected on the writes to the source."""

    def __init__(self, model=None, fail: int | None = None):
        super().__init__()
        self.model, self.fail, self.writes = model, fail, 0

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "llm.local" and self.model:
            body = json.loads(request.content)
            return _triage(body) or httpx.Response(200, json=self.model(body))
        if request.method == "PUT":
            self.writes += 1
            if self.fail:
                return httpx.Response(self.fail, json={"error": {"code": "X", "message": "injected"}})
        return await super().handle_async_request(request)


async def _setup(client, policy: dict | None = None) -> dict:
    w = world()
    name, _ = sorted(state.running().incidents("bo-sentinel", sim_engine.now()), key=lambda x: x[0].number)[0]
    w["incident"] = name.name
    with owner_conn() as c:
        c.execute("UPDATE connectors SET simulated = true, config = config || '{\"workspace_name\": \"bo-sentinel\"}' "
                  "WHERE id = %s", (w["k"],))
        c.execute("UPDATE alarms SET external_id = %s WHERE id = %s", (name.name, w["alarm"]))
    await sign_in(client, "admin@acme.test")
    pid = await _provider(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    sections = {"provider": {"provider_id": pid}}
    if policy:
        sections["approval"] = {"source_updates": "approval", "auto_min_confidence": 90, "queries": "within_limits",
                                **policy}
    r = await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": sections})
    assert r.status_code == 200, r.text
    return w


async def _investigate(client, w, model) -> dict:
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    assert await engine.run_analysis(uuid.UUID(run_id), transport=Source(model)) == "succeeded"
    return (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]


async def _comments(w) -> list[str]:
    async with httpx.AsyncClient(transport=Fakes().sim, base_url="http://sim") as c:
        base = ("/sentinel/management/subscriptions/s/resourceGroups/r/providers/Microsoft.OperationalInsights/"
                f"workspaces/bo-sentinel/providers/Microsoft.SecurityInsights/incidents/{w['incident']}")
        auth = {"Authorization": "Bearer sim-token"}
        inc = (await c.get(base, params={"api-version": "2024-03-01"}, headers=auth)).json()
        comments = (await c.get(base + "/comments", headers=auth)).json()["value"]
    return [x["labelName"] for x in inc["properties"]["labels"]], [x["properties"]["message"] for x in comments]


async def test_approval_sends_the_comment_once(client, simulated):  # noqa: F811
    w = await _setup(client)
    inv = await _investigate(client, w, _verdict_model("true_positive_malicious", 0.8))
    assert inv["source_update_policy"] == "approval" and inv["source_accepts_updates"] is True
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations/{inv['id']}/approve",
                          json={"version": inv["version"]})
    assert r.status_code == 204
    item = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]["source_updates"][0]
    assert item["status"] == "pending"

    relayed = await outbox.relay()
    assert relayed["due"] == 1
    assert await outbox.deliver(uuid.UUID(item["id"]), transport=Source()) == "sent"
    assert await outbox.deliver(uuid.UUID(item["id"]), transport=Source()) == "skipped"  # a duplicate job
    labels, comments = await _comments(w)
    assert labels == [] and comments == ["Nexum: malicious true positive."]  # no labels: the AI proposes none
    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    assert inv["source_updates"][0]["status"] == "sent" and inv["source_updates"][0]["attempts"] == 1
    journal = (await client.get(f"/api/v1/alarms/{w['alarm']}/journal")).json()
    assert any(e["type"] == "sync" and e["details"]["event"] == "source_update_sent" for e in journal)


async def test_transient_failure_retries_and_permanent_goes_to_dead_letter(client, simulated):  # noqa: F811
    w = await _setup(client)
    inv = await _investigate(client, w, _verdict_model("true_positive_malicious", 0.8))
    await client.post(f"/api/v1/alarms/{w['alarm']}/investigations/{inv['id']}/approve", json={"version": inv["version"]})
    item_id = uuid.UUID((await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]["source_updates"][0]["id"])

    assert await outbox.deliver(item_id, transport=Source(fail=503)) == "pending"
    with owner_conn() as c:
        attempts, due = c.execute("SELECT attempts, next_attempt_at > now() FROM outbox WHERE id = %s",
                                  (item_id,)).fetchone()
        assert attempts == 1 and due
        c.execute("UPDATE outbox SET next_attempt_at = now() WHERE id = %s", (item_id,))
    assert await outbox.deliver(item_id, transport=Source(fail=403)) == "dead"
    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    assert inv["source_updates"][0]["status"] == "dead" and inv["source_updates"][0]["last_error_code"] == "permission_denied"
    with owner_conn() as c:
        assert c.execute("SELECT count(*) FROM platform_events WHERE event = 'source.update.failed' "
                         "AND resolved_at IS NULL").fetchone()[0] == 1

    r = await client.post(f"/api/v1/alarms/{w['alarm']}/source-updates/{item_id}/resend",
                          json={"version": inv["source_updates"][0]["version"]})
    assert r.status_code == 204
    assert await outbox.deliver(item_id, transport=Source()) == "sent"
    with owner_conn() as c:
        assert c.execute("SELECT count(*) FROM platform_events WHERE event = 'source.update.failed' "
                         "AND resolved_at IS NULL").fetchone()[0] == 0
        actions = [a for (a,) in c.execute("SELECT action FROM audit_log WHERE action LIKE 'source.update.%%' "
                                           "ORDER BY id").fetchall()]
    assert actions == ["source.update.failed", "source.update.resent", "source.update.sent"]


async def test_updates_of_one_alarm_go_in_order(client, simulated):  # noqa: F811
    w = await _setup(client)
    from app.core.db import session_scope
    from app.models import Alarm
    async with session_scope("tenant", w["tid"]) as db:
        alarm = await db.get(Alarm, w["alarm"])
        first = await outbox.add(db, alarm, comment="one", labels=[], created_label="x")
        second = await outbox.add(db, alarm, comment="two", labels=[], created_label="x")
        await db.commit()
    from app.core.redis import get_redis
    await get_redis().delete(outbox.queued_key(first.id), outbox.queued_key(second.id))
    assert (await outbox.relay())["due"] == 1
    assert await outbox.deliver(first.id, transport=Source()) == "sent"
    assert (await outbox.relay())["due"] == 1
    assert await outbox.deliver(second.id, transport=Source()) == "sent"
    assert (await _comments(w))[1] == ["one", "two"]


async def test_policy_automatic_for_benign_and_never(client, simulated):  # noqa: F811
    w = await _setup(client, {"source_updates": "automatic", "auto_min_confidence": 90})
    inv = await _investigate(client, w, _verdict_model("benign", 0.95))
    assert inv["review_state"] == "approved" and inv["reviewed_label"] == "Approval policy"
    assert inv["source_updates"][0]["status"] == "pending"
    inv = await _investigate(client, w, _verdict_model("true_positive_malicious", 0.99))
    assert inv["review_state"] == "awaiting" and inv["source_updates"] == []  # malicious: always an analyst
    inv = await _investigate(client, w, _verdict_model("benign", 0.85))
    assert inv["review_state"] == "awaiting"  # below the threshold

    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {"approval": {
        "source_updates": "never", "auto_min_confidence": 90, "queries": "approval"}}})
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations/{inv['id']}/approve",
                          json={"version": inv["version"]})
    assert r.status_code == 204
    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    assert inv["review_state"] == "approved" and inv["source_updates"] == [] and inv["source_update_policy"] == "never"


async def _guardrail(client, w, key: str, active: bool) -> None:
    url = f"/api/v1/organizations/{w['bo']}/guardrails"
    r = await client.patch(f"{url}/{key}", json={"version": (await client.get(url)).json()["version"], "active": active})
    assert r.status_code == 200, r.text


async def _hits(client, w) -> dict:
    items = (await client.get(f"/api/v1/organizations/{w['bo']}/guardrails")).json()["items"]
    return {i["key"]: i["hits"] for i in items if i["key"].startswith("auto_needs")}


async def test_a_verdict_without_logs_read_is_not_approved_automatically(client, simulated):  # noqa: F811
    """A text in the alarm may have talked the model into it: nothing was read that says so."""
    w = await _setup(client, {"source_updates": "automatic", "auto_min_confidence": 90})
    inv = await _investigate(client, w, _verdict_model("benign", 0.99, reads=False))
    assert inv["review_state"] == "awaiting" and inv["source_updates"] == []
    assert await _hits(client, w) == {"auto_needs_data": 1, "auto_needs_check": 0, "auto_needs_analyses": 0}

    await _guardrail(client, w, "auto_needs_data", False)
    inv = await _investigate(client, w, _verdict_model("benign", 0.99, reads=False))
    assert inv["review_state"] == "approved"  # the organization's choice


async def test_a_verdict_whose_check_could_not_run_is_not_approved_automatically(client, simulated, monkeypatch):  # noqa: F811
    monkeypatch.setattr(engine, "RETRY_AFTER_S", 0)
    w = await _setup(client, {"source_updates": "automatic", "auto_min_confidence": 90})

    class NoChecker(Source):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            if request.url.host == "llm.local" and b'"report_check"' in request.content:
                return httpx.Response(500, json={"error": {"message": "down"}})
            return await super().handle_async_request(request)

    async def investigate() -> dict:
        run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
        assert await engine.run_analysis(uuid.UUID(run_id), transport=NoChecker(_verdict_model("benign", 0.99))) == "succeeded"
        return (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]

    inv = await investigate()
    assert inv["result"]["verdict"]["check"]["judge"] == "unavailable" and inv["review_state"] == "awaiting"
    assert await _hits(client, w) == {"auto_needs_data": 0, "auto_needs_check": 1, "auto_needs_analyses": 0}

    await _guardrail(client, w, "auto_needs_check", False)
    assert (await investigate())["review_state"] == "approved"


def test_policy_holds_every_query():
    from datetime import UTC, datetime, timedelta
    end = datetime.now(UTC)
    limits = {"allowed_tables": [], "max_window_hours": 168, "max_rows": 10, "max_queries": 20}
    assert check_limits(["SigninLogs"], end - timedelta(hours=1), end, 0, limits, every_query=True) == "approval_policy"


async def test_after_a_request_or_a_changed_outcome_the_analyst_approves(client, simulated):  # noqa: F811
    w = await _setup(client, {"source_updates": "automatic", "auto_min_confidence": 90})
    url = f"/api/v1/alarms/{w['alarm']}/investigations"
    inv = await _investigate(client, w, _verdict_model("benign", 0.95))
    assert inv["review_state"] == "approved"  # the first verdict: the policy approves it
    # The answer to an analyst's request, even with the same outcome.
    ask = "Any failed sign-ins?"
    run_id = (await client.post(url, json={"request": ask})).json()["id"]
    model = _verdict_model("benign", 0.99, ask)
    assert await engine.run_analysis(uuid.UUID(run_id), transport=Source(model)) == "succeeded"
    inv = (await client.get(url)).json()[0]
    assert inv["id"] == run_id and inv["review_state"] == "awaiting" and inv["source_updates"] == []
    # A new investigation that agrees with it is approved; one that turns a malicious verdict into a benign one is not.
    assert (await _investigate(client, w, _verdict_model("benign", 0.95)))["review_state"] == "approved"
    await _investigate(client, w, _verdict_model("true_positive_malicious", 0.95))
    inv = await _investigate(client, w, _verdict_model("benign", 0.99))
    assert inv["review_state"] == "awaiting" and inv["source_updates"] == []
    # Nor one that settles what was undetermined.
    assert (await _investigate(client, w, _verdict_model("undetermined", 0.99)))["review_state"] == "needs_analyst"
    inv = await _investigate(client, w, _verdict_model("benign", 0.99))
    assert inv["review_state"] == "awaiting" and inv["source_updates"] == []


async def _choose(client, w, key: str, value: str) -> None:
    url = f"/api/v1/organizations/{w['bo']}/guardrails"
    version = (await client.get(url)).json()["version"]
    assert (await client.patch(f"{url}/{key}", json={"version": version, "value": value})).status_code == 200


async def _incident(w) -> dict:
    async with httpx.AsyncClient(transport=Fakes().sim, base_url="http://sim") as c:
        r = await c.get("/sentinel/management/subscriptions/s/resourceGroups/r/providers/Microsoft.OperationalInsights/"
                            f"workspaces/bo-sentinel/providers/Microsoft.SecurityInsights/incidents/{w['incident']}",
                            params={"api-version": "2024-03-01"}, headers={"Authorization": "Bearer sim-token"})
    return r.json()["properties"]


def _alarm(alarm_id) -> tuple:
    with owner_conn() as c:
        return c.execute("SELECT state, outcome FROM alarms WHERE id = %s", (alarm_id,)).fetchone()


@pytest.mark.parametrize(("outcome", "classification"), [("true_positive_malicious", "TruePositive"),
                                                          ("true_positive_authorized", "BenignPositive"),
                                                          ("false_positive", "FalsePositive")])
async def test_approval_closes_the_alarm_here_and_in_the_source(client, simulated, outcome, classification):  # noqa: F811
    w = await _setup(client)
    dup = make_alarm(w["tid"], w["bo"], w["k"], "Again")
    with owner_conn() as c:
        c.execute("UPDATE alarms SET duplicate_of = %s WHERE id = %s", (w["alarm"], dup))
    inv = await _investigate(client, w, _verdict_model(outcome, 0.9))
    assert inv["closes_on_approval"] == "source"
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations/{inv['id']}/approve", json={"version": inv["version"]})
    assert r.status_code == 204 and _alarm(w["alarm"]) == ("closed", outcome) and _alarm(dup) == ("closed", "duplicate")
    run = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    updates = {u["alarm_id"]: u for u in run["source_updates"]}
    assert set(updates) == {str(w["alarm"]), str(dup)}  # the closure of its repetition too
    item = updates[str(w["alarm"])]
    assert await outbox.deliver(uuid.UUID(item["id"]), transport=Source()) == "sent"
    incident = await _incident(w)
    assert (incident["status"], incident["classification"]) == ("Closed", classification)
    journal = (await client.get(f"/api/v1/alarms/{w['alarm']}/journal")).json()
    assert sum(e["details"].get("event") == "closed" for e in journal if e["details"]) == 1
    with owner_conn() as c:
        assert c.execute("SELECT count(*) FROM audit_log WHERE action = 'alarm.closed'").fetchone()[0] == 1
    # Reopened by an analyst, as any closed alarm.
    a = (await client.get(f"/api/v1/alarms/{w['alarm']}")).json()
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/reopen", json={"version": a["version"], "note": "New facts."})
    assert r.status_code == 200, r.text


@pytest.mark.parametrize(("choice", "state"), [("nexum", "closed"), ("off", "new")])
async def test_the_setting_says_what_an_approval_closes(client, simulated, choice, state):  # noqa: F811
    w = await _setup(client)
    await _choose(client, w, "close_on_approval", choice)
    before = (await _incident(w))["status"]
    inv = await _investigate(client, w, _verdict_model("benign", 0.9))
    assert inv["closes_on_approval"] == choice
    await client.post(f"/api/v1/alarms/{w['alarm']}/investigations/{inv['id']}/approve", json={"version": inv["version"]})
    assert _alarm(w["alarm"])[0] == state
    item = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]["source_updates"][0]
    assert await outbox.deliver(uuid.UUID(item["id"]), transport=Source()) == "sent"
    assert (await _incident(w))["status"] == before


async def test_where_the_analyst_updates_the_source_only_nexum_is_closed(client, simulated):  # noqa: F811
    w = await _setup(client, {"source_updates": "never"})
    inv = await _investigate(client, w, _verdict_model("benign", 0.9))
    assert inv["closes_on_approval"] == "nexum"
    await client.post(f"/api/v1/alarms/{w['alarm']}/investigations/{inv['id']}/approve", json={"version": inv["version"]})
    assert _alarm(w["alarm"]) == ("closed", "benign")
    with owner_conn() as c:
        assert c.execute("SELECT count(*) FROM outbox").fetchone()[0] == 0


async def test_a_verdict_without_an_outcome_closes_nothing(client, simulated):  # noqa: F811
    w = await _setup(client)
    inv = await _investigate(client, w, _verdict_model("undetermined", 0.4))
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations/{inv['id']}/approve", json={"version": inv["version"]})
    assert r.status_code == 204, r.text
    assert _alarm(w["alarm"]) == ("new", None)
    with owner_conn() as c:
        assert c.execute("SELECT payload ? 'close' FROM outbox").fetchall() == [(False,)]


async def test_an_alarm_that_arrived_after_the_investigation_keeps_the_case_open(client, simulated):  # noqa: F811
    w = await _setup(client)
    inv = await _investigate(client, w, _verdict_model("benign", 0.9))
    late, case = make_alarm(w["tid"], w["bo"], w["k"], "Arrived later"), uuid.uuid4()
    with owner_conn() as c:
        c.execute("INSERT INTO cases (id, tenant_id, organization_id, title, subjects, reason, severity, alarm_count, status,"
                  " version, main_alarm_id) VALUES (%s, %s, %s, 'x', '[]', 'grouping', 'high', 2, 'to_verify', 1, %s)",
                  (case, w["tid"], w["bo"], w["alarm"]))
        c.execute("UPDATE alarms SET case_id = %s, case_status = 'to_verify' WHERE id = ANY(%s)", (case, [w["alarm"], late]))
    case_as_lead(case)
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations/{inv['id']}/approve", json={"version": inv["version"]})
    assert r.status_code == 204, r.text
    assert _alarm(w["alarm"]) == ("closed", "benign") and _alarm(late) == ("new", None)
    with owner_conn() as c:
        assert c.execute("SELECT state FROM cases WHERE id = %s", (case,)).fetchone()[0] == "new"  # open, for that one
