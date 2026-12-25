"""Purge: all the alarms or cases of a tenant or of some organizations, and nothing else (app/services/purge.py)."""

import uuid

import pytest
from sqlalchemy import text

from app.ai.engine import run_analysis
from app.core.db import session_scope
from app.core.redis import get_redis
from app.ingestion import queue
from app.models import AiRun, Case, JournalEntry
from app.services import purge
from tests.conftest import make_alarm, make_connector, make_organization, make_tenant, owner_conn, sign_in
from tests.test_ai import world

URL = "/api/v1/settings/data"


def q(sql, *args):
    with owner_conn() as c:
        return c.execute(sql, args).fetchall()


async def _fill(tid, org, connector, title):
    """Two alarms, one a repetition of the other, in a case; an investigation and a corrected note."""
    a, b = make_alarm(tid, org, connector, title), make_alarm(tid, org, connector, f"{title} again")
    async with session_scope("platform") as db:
        case, run, note = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        db.add(Case(id=case, tenant_id=tid, organization_id=org, title=title, subjects=[], reason="manual", severity="high",
                    alarm_count=2, lead_alarm_id=a))
        db.add(AiRun(id=run, investigation_id=run, tenant_id=tid, organization_id=org, alarm_id=a, kind="investigation",
                     mode="hybrid", trigger="manual", status="succeeded", requested_label="t"))
        db.add(JournalEntry(id=note, tenant_id=tid, alarm_id=a, author_label="t", type="note", body="x"))
        await db.flush()
        db.add(JournalEntry(tenant_id=tid, alarm_id=a, author_label="t", type="note", body="y", refers_to=note))
        await db.execute(text("UPDATE alarms SET case_id = :c, case_status = 'confirmed' WHERE id IN (:a, :b)"),
                         {"c": case, "a": a, "b": b})
        await db.execute(text("UPDATE alarms SET duplicate_of = :a WHERE id = :b"), {"a": a, "b": b})
        await db.commit()
    return a, run


@pytest.fixture
async def two(client):
    """The tenant of the admin who is signed in, with two organizations, and another tenant."""
    w = world()
    w["en"] = make_organization(w["tid"], "Energia Nord")
    other = make_tenant("Other SOC")
    w["other"] = make_organization(other, "Elsewhere")
    w["run"] = (await _fill(w["tid"], w["bo"], w["k"], "Ransomware"))[1]
    await _fill(w["tid"], w["en"], make_connector(w["tid"], w["en"], "EN-PROD"), "Beacon")
    await _fill(other, w["other"], make_connector(other, w["other"], "OT-PROD"), "Scan")
    await sign_in(client, "admin@acme.test")
    return w


def left():
    return (dict(q("SELECT o.name, count(a.id) FROM organizations o LEFT JOIN alarms a ON a.organization_id = o.id GROUP BY 1")),
            dict(q("SELECT o.name, count(c.id) FROM organizations o LEFT JOIN cases c ON c.organization_id = o.id GROUP BY 1")))


async def test_counts_and_purge_of_one_organization(client, two):
    assert [(x["name"], x["alarms"], x["cases"]) for x in (await client.get(URL)).json()] == [
        ("Banca Orizzonte", 3, 1), ("Energia Nord", 2, 1)]  # never another tenant's
    r = await client.post(f"{URL}/purge", json={"organization_ids": [str(two["bo"])], "alarms": True})
    assert r.status_code == 200 and r.json() == {"alarms": 3, "cases": 1}, r.text
    assert left() == ({"Banca Orizzonte": 0, "Energia Nord": 2, "Elsewhere": 2},
                      {"Banca Orizzonte": 0, "Energia Nord": 1, "Elsewhere": 1})
    assert q("SELECT count(*) FROM ai_runs WHERE id = %s", two["run"])[0][0] == 0
    who, changes = q("SELECT actor_label, changes FROM audit_log WHERE action = 'data.purged'")[0]
    assert who == "admin@acme.test" and changes == {"deleted": "alarms_and_cases", "alarms": 3, "cases": 1,
                                                     "organizations": ["Banca Orizzonte"]}


async def test_the_whole_tenant_and_only_it_and_only_its_data(client, two):
    gone = {"alarms", "alarm_entities", "journal_entries", "ai_runs", "cases", "audit_log", "sessions"}
    tables = [t for (t,) in q("SELECT tablename FROM pg_tables WHERE schemaname = 'public'") if t not in gone]
    def rest():
        return {t: sorted(map(repr, q(f"SELECT * FROM {t}"))) for t in tables}  # noqa: S608
    before = rest()
    r = await client.post(f"{URL}/purge", json={"alarms": True})
    assert r.json() == {"alarms": 5, "cases": 2}, r.text
    assert left()[0] == {"Banca Orizzonte": 0, "Energia Nord": 0, "Elsewhere": 2}
    assert rest() == before
    assert q("SELECT changes->>'organizations' FROM audit_log WHERE action = 'data.purged'") == [("all",)]
    assert await run_analysis(two["run"]) != "succeeded"  # a job left in the queue for a deleted run does nothing
    assert (await client.post(f"{URL}/purge", json={"alarms": True})).json() == {"alarms": 0, "cases": 0}


async def test_cases_only_leave_their_alarms(client, two):
    r = await client.post(f"{URL}/purge", json={"organization_ids": [str(two["en"])], "alarms": False})
    assert r.json() == {"alarms": 0, "cases": 1}
    assert left() == ({"Banca Orizzonte": 3, "Energia Nord": 2, "Elsewhere": 2},
                      {"Banca Orizzonte": 1, "Energia Nord": 0, "Elsewhere": 1})
    rows = q("SELECT DISTINCT case_id, case_status, version FROM alarms WHERE organization_id = %s", two["en"])
    assert rows == [(None, None, 2)]


async def test_refused_while_something_works_and_for_those_who_may_not(client, two, monkeypatch):
    before = left()
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET status = 'running' WHERE id = %s", (two["run"],))
    r = await client.post(f"{URL}/purge", json={"alarms": True})
    assert r.status_code == 409 and r.json()["error"]["code"] == "purge_investigations_running"
    assert r.json()["error"]["details"]["running"] == 1
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET status = 'succeeded' WHERE id = %s", (two["run"],))
    monkeypatch.setattr(purge, "IMPORT_WAIT_S", 0)
    await get_redis().set(queue.lock_key(two["k"]), "worker")
    r = await client.post(f"{URL}/purge", json={"alarms": True})
    assert r.status_code == 409 and r.json()["error"]["code"] == "purge_import_running"
    assert await get_redis().exists(queue.lock_key(two["k"]))  # the worker's
    await get_redis().delete(queue.lock_key(two["k"]))
    r = await client.post(f"{URL}/purge", json={"organization_ids": [str(two["bo"]), str(two["other"])], "alarms": True})
    assert r.status_code == 404  # an organization of another tenant: nothing is deleted
    assert (await client.post(f"{URL}/purge", json={"organization_ids": [], "alarms": True})).status_code == 422
    await sign_in(client, "lead@acme.test")
    assert (await client.get(URL)).status_code == 403
    assert (await client.post(f"{URL}/purge", json={"alarms": True})).status_code == 403
    assert left() == before


async def test_the_function_works_only_on_the_tenant_of_the_transaction(two):
    call = text("SELECT alarms, cases FROM purge_organizations(ARRAY[:o]::uuid[], true)")
    async with session_scope("tenant", two["tid"]) as db:
        assert tuple((await db.execute(call, {"o": two["other"]})).one()) == (0, 0)
        with pytest.raises(Exception, match="permission denied"):
            await db.execute(text("DELETE FROM journal_entries"))
    async with session_scope("platform") as db:
        with pytest.raises(Exception, match="needs the scope of a tenant"):
            await db.execute(call, {"o": two["bo"]})
