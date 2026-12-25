"""What is turned off does not work on its own (docs/DESIGN.md, *Turned off*): a source is neither read, queried nor
written to; an organization not active, or a suspended tenant, imports nothing and starts nothing on its own."""

import datetime as dt
import uuid

import pytest

from app.ai import engine, runs
from app.cases import case_runs, grouping
from app.core.db import session_scope
from app.ingestion.schedule import check_stale, enqueue_due
from app.investigation import schema
from app.investigation.source_query import run_query
from app.models import Alarm, Case
from app.services.context import system_actor
from app.sync import outbox
from tests.conftest import make_organization, owner_conn, sign_in
from tests.sentinel_fake import FakeAzure, incident
from tests.test_ai import world
from tests.test_ingestion import q
from tests.test_ingestion import run as fetch
from tests.test_source_updates import Source


def _problem(w):
    with owner_conn() as c:
        c.execute("INSERT INTO platform_events (tenant_id, component, severity, event, message) VALUES "
                  "(%s, %s, 'warning', 'connector.state.changed', 'x')", (w["tid"], f"connector:{_source(w)}"))


def _source(w):
    return q("SELECT connector_id FROM alarms WHERE id = %s", w["alarm"])[0][0]


def _open_problems():
    return q("SELECT count(*) FROM platform_events WHERE resolved_at IS NULL")[0][0]


async def _turn(client, w, what, on):
    if what == "organization":
        o = (await client.get(f"/api/v1/organizations/{w['bo']}")).json()
        r = await client.patch(f"/api/v1/organizations/{w['bo']}", json={"version": o["version"], "active": on})
        assert r.status_code == 200, r.text
    else:
        with owner_conn() as c:
            c.execute("UPDATE tenants SET status = %s, updated_at = now() WHERE id = %s",
                      ("active" if on else "suspended", w["tid"]))


@pytest.mark.parametrize("what", ["organization", "tenant"])
async def test_off_imports_and_starts_nothing_until_it_is_on_again(client, what):
    w = world()
    await sign_in(client, "admin@acme.test")
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "automatic": {"enabled": True, "min_severity": "low"}}})
    async with session_scope("platform") as db:
        await grouping.run(db)
    cid = _source(w)
    due = (await enqueue_due())["connectors"]
    await _turn(client, w, what, False)

    assert (await enqueue_due())["connectors"] < due
    assert (await fetch(cid, FakeAzure([incident("a1", 1)]))).status == "skipped"  # one already queued
    assert (await schema.queue_due())["due"] == 0
    async with session_scope("platform") as db:
        assert (await runs.queue_automatic(db))["queued"] == 0
    with owner_conn() as c:  # not read for a week: no problem while off, nor at once when it is on again
        c.execute("UPDATE connectors SET updated_at = now() - interval '9 days'")
        c.execute("INSERT INTO connector_state (connector_id, tenant_id, health, consecutive_failures, last_success_at) VALUES "
                  "(%s, %s, 'healthy', 0, now() - interval '8 days') ON CONFLICT (connector_id) DO UPDATE SET "
                  "health = 'healthy', last_success_at = excluded.last_success_at", (cid, w["tid"]))
    before = _open_problems()
    await check_stale()
    assert q("SELECT health FROM connector_state WHERE connector_id = %s", cid) == [("healthy",)]

    await _turn(client, w, what, True)
    await check_stale()
    assert _open_problems() == before
    async with session_scope("platform") as db:
        assert (await runs.queue_automatic(db))["queued"] == 1
    assert (await fetch(cid, FakeAzure([incident("a1", 1)]))).status == "succeeded"


async def test_a_case_of_an_organization_that_is_off_starts_no_investigation(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "automatic": {"enabled": True, "min_severity": "low"}}})
    async with session_scope("tenant", w["tid"]) as db:
        case = Case(tenant_id=w["tid"], organization_id=w["bo"], lead_alarm_id=w["alarm"], title="C", severity="high",
                    reason="grouping")
        db.add(case)
        await db.flush()
        (await db.get(Alarm, w["alarm"])).case_id = case.id
        await db.commit()
    await _turn(client, w, "organization", False)
    async with session_scope("tenant", w["tid"]) as db:
        assert await case_runs.request_assessment(db, await db.get(Case, case.id)) is None
    await _turn(client, w, "organization", True)
    async with session_scope("tenant", w["tid"]) as db:
        assert await case_runs.request_assessment(db, await db.get(Case, case.id)) is not None


async def test_turning_an_organization_off_ends_the_problems_of_its_sources(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    _problem(w)
    other = make_organization(w["tid"], "Another")
    o = (await client.get(f"/api/v1/organizations/{other}")).json()
    await client.patch(f"/api/v1/organizations/{other}", json={"version": o["version"], "active": False})
    assert _open_problems() == 1  # not its source
    await _turn(client, w, "organization", False)
    assert _open_problems() == 0


async def test_a_source_that_is_off_is_not_queried(client):
    w = world()
    with owner_conn() as c:
        c.execute("UPDATE connectors SET enabled = false")
    now = dt.datetime.now(dt.UTC)
    async with session_scope("tenant", w["tid"]) as db:
        out = await run_query(db, system_actor(), await db.get(Alarm, w["alarm"]), "SigninLogs",
                              now - dt.timedelta(hours=1), now, approved=True, transport=Source(fail=500))
    assert (out.status, out.reason) == ("refused", "source_off")
    assert await schema.refresh(_source(w)) == "skipped"


async def test_an_update_for_a_source_that_is_off_is_not_sent_and_says_so(client):
    w = world()
    async with session_scope("tenant", w["tid"]) as db:
        item = await outbox.add(db, await db.get(Alarm, w["alarm"]), comment="x", created_label="Ana")
        await db.commit()
    with owner_conn() as c:
        c.execute("UPDATE connectors SET enabled = false")
    assert await outbox.deliver(uuid.UUID(str(item.id)), transport=Source(fail=500)) == "dead"
    assert q("SELECT last_error_code, attempts FROM outbox") == [("source_off", 1)]
    assert q("SELECT details->>'error_code' FROM journal_entries WHERE details->>'event' = 'source_update_failed'") \
        == [("source_off",)]
    assert _open_problems() == 0  # an administrator's choice


@pytest.mark.parametrize("what", ["organization", "tenant"])
async def test_an_automatic_investigation_still_queued_waits_until_it_is_on_again(client, what):
    w = world()
    await sign_in(client, "admin@acme.test")
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "automatic": {"enabled": True, "min_severity": "low"}}})
    async with session_scope("platform") as db:
        await grouping.run(db)
        assert (await runs.queue_automatic(db))["queued"] == 1
    run_id = q("SELECT id FROM ai_runs")[0][0]
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET created_at = now() - interval '10 minutes'")
    await _turn(client, w, what, False)
    assert await engine.run_analysis(run_id) == "queued"
    async with session_scope("platform") as db:
        assert (await runs.queue_automatic(db))["requeued"] == 0

    await _turn(client, w, what, True)
    async with session_scope("platform") as db:
        assert (await runs.queue_automatic(db))["requeued"] == 1
    assert await engine.run_analysis(run_id) == "failed"  # taken: no provider is set here
    assert q("SELECT error_code FROM ai_runs") == [("no_provider",)]


async def test_an_investigation_an_analyst_asked_for_runs_in_an_organization_that_is_off(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    await _turn(client, w, "organization", False)
    assert await engine.run_analysis(uuid.UUID(run_id)) == "failed"
    assert q("SELECT error_code FROM ai_runs") == [("no_provider",)]


async def test_an_analyst_starts_one_while_the_automatic_one_waits_for_the_organization(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "automatic": {"enabled": True, "min_severity": "low"}}})
    async with session_scope("platform") as db:
        await grouping.run(db)
        await runs.queue_automatic(db)
    start = f"/api/v1/alarms/{w['alarm']}/investigations"
    assert (await client.post(start)).status_code == 409  # at work: the automatic one is about to run
    await _turn(client, w, "organization", False)
    await engine.run_analysis(q("SELECT id FROM ai_runs")[0][0])
    r = await client.post(start)
    assert r.status_code == 201, r.text
    assert await engine.run_analysis(uuid.UUID(r.json()["id"])) == "failed"
    assert q("SELECT trigger, error_code FROM ai_runs ORDER BY trigger") == [("automatic", "stopped"), ("manual", "no_provider")]
