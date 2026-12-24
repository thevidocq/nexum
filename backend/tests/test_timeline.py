"""The alarm's timeline: every decision on an investigation is in it, those made before included, and the page has a
text for every event the backend writes."""

import json
import os
import re
import uuid
from pathlib import Path

from app.ai import engine
from tests.conftest import make_alarm, make_connector, make_organization, make_tenant, make_user, owner_conn, sign_in
from tests.test_investigation import simulated  # noqa: F401  (fixture)
from tests.test_verdict_check import Checker, _start

ROOT = Path(__file__).resolve().parents[2]


async def _journal(client, alarm) -> list[dict]:
    return (await client.get(f"/api/v1/alarms/{alarm}/journal")).json()


async def test_request_rejection_new_investigation_and_approval_are_in_the_timeline(client, simulated, monkeypatch):  # noqa: F811
    monkeypatch.setattr(engine, "RETRY_AFTER_S", 0)
    w, run_id = await _start(client, "off")
    assert await engine.run_analysis(uuid.UUID(run_id), transport=Checker(reject=0)) == "succeeded"
    url = f"/api/v1/alarms/{w['alarm']}/investigations"
    inv = (await client.get(url)).json()[0]
    r = await client.post(f"{url}/{run_id}/reject", json={"version": inv["version"], "reason": "The host is a test one.",
                                                          "investigate_again": True})
    assert r.status_code < 300, r.text
    events = [(e["details"]["event"], e["body"], e["author_label"]) for e in reversed(await _journal(client, w["alarm"]))
              if e["type"] == "mentis"]
    assert [e[0] for e in events] == ["investigation_requested", "ai_investigation", "verdict_rejected",
                                      "investigation_requested"]
    assert events[2][1] == "The host is a test one." and events[3][1] == ""  # the reason is shown once
    assert events[2][2] not in ("", "AI", "Nexum")  # who rejected it
    again = (await client.get(url)).json()[0]
    assert await engine.run_analysis(uuid.UUID(again["id"]), transport=Checker(reject=0)) == "succeeded"
    again = (await client.get(url)).json()[0]
    assert (await client.post(f"{url}/{again['id']}/approve", json={"version": again["version"]})).status_code == 204
    last = next(e for e in await _journal(client, w["alarm"]) if e["type"] == "mentis")
    assert last["details"]["event"] == "verdict_approved" and last["details"]["outcome"]


async def test_the_decisions_already_made_are_written_by_the_migration(client, simulated, monkeypatch):  # noqa: F811
    from alembic import command
    from alembic.config import Config

    monkeypatch.setattr(engine, "RETRY_AFTER_S", 0)
    w, run_id = await _start(client, "off")
    assert await engine.run_analysis(uuid.UUID(run_id), transport=Checker(reject=0)) == "succeeded"
    url = f"/api/v1/alarms/{w['alarm']}/investigations"
    inv = (await client.get(url)).json()[0]
    await client.post(f"{url}/{run_id}/reject", json={"version": inv["version"], "reason": "Wrong host.",
                                                      "investigate_again": True})

    def shape(entries):
        return [(e["details"]["event"], e["body"], e["author_label"], e["created_at"][:13]) for e in entries
                if e["type"] == "mentis" and e["details"]["event"] != "ai_investigation"]

    before = shape(await _journal(client, w["alarm"]))
    with owner_conn() as c:  # as they were before: in the audit log only
        c.execute("DELETE FROM journal_entries WHERE type = 'mentis' AND details->>'event' <> 'ai_investigation'")
    here = os.path.dirname(os.path.dirname(__file__))
    cfg = Config(os.path.join(here, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(here, "migrations"))
    command.downgrade(cfg, "0038")
    command.upgrade(cfg, "head")
    assert shape(await _journal(client, w["alarm"])) == before and len(before) == 3


def test_the_page_has_a_text_for_every_event():
    source = "\n".join(p.read_text() for p in (ROOT / "backend/app").rglob("*.py") if p.name != "logging.py")
    written = set(re.findall(r'"event": "([a-z_]+)"', source))
    written |= set(re.findall(r'history\.record\([^"]*"([a-z_]+)"', source))
    page = (ROOT / "frontend/src/pages/alarms/JournalTab.tsx").read_text()
    assert {"verdict_rejected", "source_update_sent"} <= written
    assert written - set(re.findall(r'case "([a-z_]+)"', page)) == set()


async def test_a_held_query_authorized_by_an_analyst_is_audited_when_it_fails_too(client):
    tid = make_tenant("Acme")
    org = make_organization(tid, "Alpha")
    make_user("ana@acme.test", "soc_lead", tid, mfa_required=False)
    alarm, run = make_alarm(tid, org, make_connector(tid, org), "Alarm"), uuid.uuid4()
    with owner_conn() as c:
        c.execute("INSERT INTO ai_runs (id, tenant_id, organization_id, alarm_id, kind, mode, trigger, status, review_state, "
                  "requested_label, investigation_id, version, input_tokens, output_tokens) VALUES "
                  "(%s,%s,%s,%s,'investigation','llm','manual','succeeded','awaiting','x',%s,1,0,0)", (run, tid, org, alarm, run))
        c.execute("INSERT INTO investigation_steps (id, tenant_id, run_id, alarm_id, seq, kind, status, data, version) VALUES "
                  "(gen_random_uuid(),%s,%s,%s,1,'query','held',%s,1)", (tid, run, alarm, json.dumps(
                      {"query": "SigninLogs | take 1", "start": "2026-12-01T00:00:00+00:00", "end": "2026-12-02T00:00:00+00:00",
                       "tables": ["SigninLogs"], "purpose": "Sign-ins", "reason": "window_too_long"})))
    await sign_in(client, "ana@acme.test")
    r = await client.post(f"/api/v1/alarms/{alarm}/investigations/{run}/steps/1/run",  # not a query: refused, never sent
                          json={"version": 1, "query": "SELECT 1"})
    assert r.status_code == 200 and r.json()["status"] == "refused"
    with owner_conn() as c:
        rows = c.execute("SELECT actor_label, outcome, changes FROM audit_log WHERE action = 'source.query.run'").fetchall()
    reason = r.json()["data"]["reason"]
    assert [(a, o, d["approved"], d["error"]) for a, o, d in rows] == [("ana@acme.test", "failed", True, reason)]
