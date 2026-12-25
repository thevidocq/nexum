"""The trace of an investigation: who the agent talked to, in order, with times and tokens; for old runs too."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from app.ai import engine
from app.integrations import instances
from app.investigation.trace import build
from tests.conftest import make_tenant, make_user, owner_conn, sign_in
from tests.test_investigation import simulated  # noqa: F401  (fixture)
from tests.test_verdict_check import Checker, _start

T0 = datetime(2026, 12, 24, 9, 0, tzinfo=UTC)


def _at(s: float) -> datetime:
    return T0 + timedelta(seconds=s)


def _req(end: float, s: float, service: str = "llm", purpose: str = "analysis", outcome: str = "succeeded"):
    return SimpleNamespace(service=service, purpose=purpose, created_at=_at(end), duration_ms=int(s * 1000), model="m",
                           input_tokens=100, output_tokens=10, outcome=outcome, error_code=None)


def _step(seq: int, kind: str, at: float, status: str = "ok", **data):
    return SimpleNamespace(seq=seq, kind=kind, created_at=_at(at), status=status, data=data)


def _line(exchanges):
    return [(e.party, (e.started_at - T0).total_seconds(), e.ended_at and (e.ended_at - T0).total_seconds(), e.seq)
            for e in exchanges]


def test_an_old_run_is_read_from_its_requests_and_steps():
    steps = [_step(1, "triage", 5, context={"answer": "a"}), _step(2, "query", 45), _step(3, "related", 46),
             _step(4, "context", 46, answer="b")]
    requests = [_req(5, 5), _req(30, 25, "mentis", "context"), _req(40, 10), _req(70, 24, "mentis", "context"), _req(60, 14)]
    assert _line(build(T0, steps, requests)) == [
        ("alarm", 0, 5, 1), ("knowledge", 5, 30, 1), ("model", 30, 40, None), ("source", 40, 45, 2), ("related", 45, 46, 3),
        ("model", 46, 60, None), ("knowledge", 46, 70, 4)]


def test_what_is_going_on_has_no_end_and_is_not_shown_twice():
    steps = [_step(1, "triage", 5)]
    requests = [_req(5, 5, purpose="classification"), _req(12, 7, purpose="model")]
    query = {"kind": "query", "detail": "Sign-ins", "since": _at(12.1).timestamp()}
    last = build(T0, steps, requests, query)[-1]
    assert (last.party, last.ended_at, last.status, last.detail) == ("source", None, "running", "Sign-ins")
    over = {"kind": "model", "since": _at(5).timestamp()}  # its request is already in the log
    assert all(e.ended_at for e in build(T0, steps, requests, over))
    waiting = [*steps, _step(2, "context", 12, "running")]
    mentis = [e for e in build(T0, waiting, requests, {"kind": "mentis", "since": _at(12).timestamp()}) if not e.ended_at]
    assert [(e.party, e.seq) for e in mentis] == [("knowledge", 2)]
    first = build(T0, [], [], {"kind": "model", "since": _at(0).timestamp()})
    assert [(e.party, e.ended_at) for e in first] == [("alarm", None)]


async def test_the_trace_of_an_investigation_and_who_can_read_it(client, simulated, monkeypatch):  # noqa: F811
    monkeypatch.setattr(engine, "RETRY_AFTER_S", 0)
    w, run_id = await _start(client, "warn")
    assert await engine.run_analysis(uuid.UUID(run_id), transport=Checker(reject=0)) == "succeeded"
    url = f"/api/v1/alarms/{w['alarm']}/investigations/{run_id}/trace"
    body = (await client.get(url)).json()
    parties = [e["party"] for e in body["exchanges"]]
    assert parties[0] == "alarm" and parties[-1] == "check" and "model" in parties
    assert all(e["ended_at"] for e in body["exchanges"]) and body["finished_at"]
    run = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    assert sum(e["input_tokens"] for e in body["exchanges"]) == run["input_tokens"]
    assert (await client.get(url.replace(run_id, str(uuid.uuid4())))).status_code == 404
    make_user("admin@globex.test", "tenant_admin", make_tenant("Globex"))
    await sign_in(client, "admin@globex.test")
    assert (await client.get(url)).status_code == 404  # another tenant


def test_each_integration_is_on_its_own():
    steps = [_step(1, "lookup", 10, integration="vt-prod", product="VirusTotal"),
             _step(2, "lookup", 14, "failed", integration="jira", product="Jira")]
    since = _at(20).timestamp()
    got = build(_at(0), steps, [], {"kind": "lookup", "detail": "VirusTotal (vt-prod)", "since": since})
    assert [(e.party, e.integration, e.status) for e in got] == [
        ("integration", "vt-prod", "ok"), ("integration", "jira", "failed"), ("integration", "vt-prod", "running")]


async def test_the_trace_names_the_integrations_the_agent_can_ask_and_those_it_asked(client, simulated, monkeypatch):  # noqa: F811
    async def all_on(_db):
        return {"virustotal", "defender", "soar_webhook"}

    monkeypatch.setattr(instances, "enabled_plugins", all_on)
    of_type = {"virustotal": ("VirusTotal", "threat_intel"), "defender": ("Defender", "edr"), "soar_webhook": ("Webhook", "soar")}
    monkeypatch.setattr(instances.registry, "get", lambda name: SimpleNamespace(
        manifest=SimpleNamespace(label=of_type[name][0], type=of_type[name][1])))
    w, run_id = await _start(client, "warn")
    with owner_conn() as c:
        for name, plugin, on in (("vt", "virustotal", True), ("edr", "defender", True), ("old", "defender", False),
                                 ("playbooks", "soar_webhook", True)):
            c.execute("INSERT INTO integrations (id, tenant_id, organization_id, plugin, name, config, enabled, version) "
                      "VALUES (%s, %s, %s, %s, %s, '{}', %s, 1)", (uuid.uuid4(), w["tid"], w["bo"], plugin, name, on))
        c.execute("INSERT INTO investigation_steps (id, tenant_id, run_id, alarm_id, seq, kind, status, version, data) VALUES "
                  "(%s, %s, %s, %s, 1, 'lookup', 'ok', 1, %s)", (uuid.uuid4(), w["tid"], run_id, w["alarm"], json.dumps(
                      {"integration": "vt", "product": "VirusTotal", "type": "threat_intel", "records": []})))
        c.execute("UPDATE ai_runs SET status = 'running', started_at = now() WHERE id = %s", (run_id,))
    url = f"/api/v1/alarms/{w['alarm']}/investigations/{run_id}/trace"
    body = (await client.get(url)).json()
    assert [(i["name"], i["type"]) for i in body["integrations"]] == [("edr", "edr"), ("vt", "threat_intel")]
    assert body["exchanges"][0]["integration"] == "vt"
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET status = 'failed', finished_at = now() WHERE id = %s", (run_id,))
    assert [i["name"] for i in (await client.get(url)).json()["integrations"]] == ["vt"]


def test_a_question_to_mentis_given_up_does_not_take_the_time_of_the_next():
    steps = [_step(2, "context", 5, "failed", error_code="interrupted"), _step(3, "context", 20, answer="A"),
             _step(4, "context", 31, "failed", error_code="mentis_timeout", error_detail="No answer.")]
    requests = [_req(30, 8, "mentis", "context"), _req(60, 20, "mentis", "context", "failed")]
    got = {e.seq: (e.status, (e.ended_at - T0).total_seconds()) for e in build(_at(0), steps, requests)}
    assert got == {2: ("failed", 5), 3: ("ok", 30), 4: ("failed", 60)}
