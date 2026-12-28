"""Regressions from the bug review of the 0.9 case model: no loop of follow-ups, one active run per alarm, the
automatic minimum severity, the lead leaving its case, the owner recorded before the takeover, no case of one alarm
from a chain, settings and saved queue state validation."""

import json
import uuid

import psycopg
import pytest

from app.cases import case_runs, chains
from app.core.db import session_scope
from app.models import AiRun
from tests.conftest import case_as_lead, make_alarm, make_user, owner_conn, sign_in
from tests.test_ai import world
from tests.test_case_grouping import NOW, H, _alarm, _case, _group, _row, _set, _settings, _world


async def _auto(client, **automatic):
    await sign_in(client, "admin@acme.test")
    t = (await client.get("/api/v1/ai/settings")).json()
    r = await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "automatic": {"enabled": True, "min_severity": "low", **automatic}}}, headers=H)
    assert r.status_code == 200, r.text


def _finish(run_id, verdict):
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET status = 'succeeded', finished_at = now(), review_state = 'approved', "
                  "result = %s WHERE id = %s", (json.dumps({"verdict": verdict}), run_id))


async def test_no_loop_of_follow_ups_without_an_assessment(client):
    w = _world()
    await _auto(client)
    _alarm(w, "Inbox rule", hours_ago=1, account="a.ferri")
    await _group()
    case_id = _row(w["alarm"], "case_id")
    with owner_conn() as c:
        [(run_id,)] = c.execute("SELECT id FROM ai_runs").fetchall()
    for verdict in ({}, {"chain": None}):  # no candidates were offered (grouping off since): no follow-up
        _finish(run_id, verdict)
        async with session_scope("tenant", w["tid"]) as db:
            assert await case_runs.after_run(db, await db.get(AiRun, run_id)) is None
    pending = [str(a) for a in (w["alarm"],) if a != _case(case_id, "main_alarm_id")]
    # The model gave no chain, but the candidates were offered: seen, so no follow-up either.
    _finish(run_id, {"chain": {"role": None, "alarms": [], "assessed": [], "offered": pending
                               + [str(x) for x in _members(case_id)]}})
    async with session_scope("tenant", w["tid"]) as db:
        assert await case_runs.after_run(db, await db.get(AiRun, run_id)) is None


def _members(case_id):
    with owner_conn() as c:
        return [r[0] for r in c.execute("SELECT id FROM alarms WHERE case_id = %s", (case_id,)).fetchall()]


def test_the_database_keeps_one_active_run_per_alarm(client):
    w = _world()
    with owner_conn() as c:
        sql = ("INSERT INTO ai_runs (id, tenant_id, organization_id, alarm_id, mode, trigger, status, kind, "
               "investigation_id, requested_label, input_tokens, output_tokens) "
               "VALUES (%s, %s, %s, %s, 'llm', 'manual', 'queued', 'investigation', %s, 'x', 0, 0)")
        a, b = uuid.uuid4(), uuid.uuid4()
        c.execute(sql, (a, w["tid"], w["bo"], w["alarm"], a))
        with pytest.raises(psycopg.errors.UniqueViolation):
            c.execute(sql, (b, w["tid"], w["bo"], w["alarm"], b))


async def test_case_runs_respect_the_automatic_minimum_severity(client):
    w = _world()
    await _auto(client, min_severity="critical")
    _alarm(w, "Inbox rule", hours_ago=1, account="a.ferri")
    out = await _group()
    assert _row(w["alarm"], "case_id") and out["investigations"] == 0


async def test_the_lead_leaving_its_case_hands_it_to_the_earliest_alarm(client):
    w = _world()
    second = _alarm(w, "Inbox rule", hours_ago=1, account="a.ferri")
    third = _alarm(w, "Token theft", hours_ago=0.5, account="a.ferri")
    await _group()
    case_id = _row(w["alarm"], "case_id")
    lead = _case(case_id, "main_alarm_id")
    await sign_in(client, "admin@acme.test")
    version = (await client.get(f"/api/v1/cases/{case_id}")).json()["version"]
    r = await client.post(f"/api/v1/cases/{case_id}/alarms/{lead}/detach", json={"version": version}, headers=H)
    assert r.status_code == 200, r.text
    new_lead = _case(case_id, "main_alarm_id")
    assert new_lead != lead and _row(new_lead, "case_id") == case_id
    assert r.json()["main_alarm_id"] == str(new_lead)
    assert {second, third, w["alarm"]} - {lead} == set(_members(case_id))


async def test_the_owner_takeover_records_the_previous_owner_and_acknowledges(client):
    w = _world()
    ana = make_user("ana@acme.test", "analyst", w["tid"], mfa_required=False)
    bob = make_user("bob@acme.test", "analyst", w["tid"], mfa_required=False)
    _alarm(w, "Inbox rule", hours_ago=1, account="a.ferri")
    await _group()
    case_id = _row(w["alarm"], "case_id")
    _set(_case(case_id, "main_alarm_id"), owner_id=ana, state="acknowledged", acknowledged_at=NOW)
    case_as_lead(case_id)
    taken = _alarm(w, "Token theft", hours_ago=0.5, account="a.ferri")
    _set(taken, owner_id=bob, state="acknowledged", acknowledged_at=NOW)
    fresh = _alarm(w, "Mailbox export", hours_ago=0.4, account="a.ferri")
    await _group()
    with owner_conn() as c:
        [(details,)] = c.execute("SELECT details FROM journal_entries WHERE alarm_id = %s AND "
                                 "details->>'event' = 'owner_from_case'", (taken,)).fetchall()
    assert details["from"] == str(bob) and details["to"] == str(ana)
    assert _row(fresh, "owner_id") == ana and _row(fresh, "state") == "acknowledged"


async def test_a_chain_into_other_cases_forms_no_case_of_one_alarm(client):
    w = _world()
    a1 = _alarm(w, "Inbox rule", hours_ago=1, account="a.ferri")
    await _group()
    in_case = _row(a1, "case_id")
    lone = make_alarm(w["tid"], w["bo"], w["k"], "Unrelated lone alarm")
    async with session_scope("tenant", w["tid"]) as db:
        out = await chains.propose(db, lone, {"chain": {"alarms": [{"alarm_id": str(a1)}]}})
        await db.commit()
    assert out is None and _row(lone, "case_id") is None and _row(a1, "case_id") == in_case


async def test_grouping_settings_are_consistent(client):
    _world()
    await sign_in(client, "admin@acme.test")
    for bad, field in (({"group_entities": []}, "group_entities"),
                       ({"ip_window_hours": 48, "idle_hours": 24}, "ip_window_hours")):
        t, sections = await _settings(client, **bad)
        r = await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": sections}, headers=H)
        assert r.status_code == 422 and r.json()["error"]["details"]["field"] == field


async def test_saved_queue_state_drops_what_the_user_cannot_see(client):
    _world()
    await sign_in(client, "admin@acme.test")
    state = {"view": "open", "connector_id": str(uuid.uuid4())}
    assert (await client.put("/api/v1/account/alarm-queue", json=state, headers=H)).status_code == 204
    assert (await client.get("/api/v1/auth/me")).json()["alarm_queue_state"]["connector_id"] is None


async def test_case_search_by_entity_reference_and_number(client):
    """An entity or a reference of its alarms finds the case; the digits of a host or of a hash are no case number."""
    w = world()
    first = make_alarm(w["tid"], w["bo"], w["k"], "Beaconing")
    second = make_alarm(w["tid"], w["bo"], w["k"], "Beaconing again")
    digest = "9" * 64
    with owner_conn() as c:
        number = c.execute(
            "INSERT INTO cases (id, tenant_id, organization_id, title, reason, severity, alarm_count, version, main_alarm_id) "
            "VALUES (gen_random_uuid(), %s, %s, 'Alarms correlated on a.ferri', 'grouping', 'high', 2, 1, %s) RETURNING number",
            (w["tid"], w["bo"], first)).fetchone()[0]
        c.execute("UPDATE alarms SET case_id = (SELECT id FROM cases WHERE number = %s), external_ref = '#88001' WHERE id = %s",
                  (number, first))
        c.execute("UPDATE alarms SET case_id = (SELECT id FROM cases WHERE number = %s) WHERE id = %s", (number, second))
        for type_, value in (("ip", "185.42.230.168"), ("file_hash", digest)):
            c.execute("INSERT INTO alarm_entities (tenant_id, alarm_id, type, value) VALUES (%s,%s,%s,%s)",
                      (w["tid"], second, type_, value))
    await sign_in(client, "admin@acme.test")

    async def found(q: str) -> int:
        r = await client.get("/api/v1/cases", params={"view": "all", "q": q})
        assert r.status_code == 200, r.text
        return len(r.json())

    for q in ("185.42.230.168", digest, "#88001", f"CASE-{number}", f"case {number}", str(number), "ferri", "Orizzonte"):
        assert await found(q) == 1, q
    for q in (f"WS-X{number}", "8" * 64, "a_ferri", "%"):  # another host, an unknown hash, no wildcards
        assert await found(q) == 0, q
