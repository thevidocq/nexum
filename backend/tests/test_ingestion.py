"""Ingestion guarantees: idempotency, cursor, no overwrite of newer data, handling fields untouched,
quarantine, filters, health and circuit breaker, job queue."""

import httpx

from app.ingestion import queue, runner
from app.ingestion.schedule import enqueue_due
from tests.conftest import make_connector, make_organization, make_tenant, owner_conn
from tests.sentinel_fake import FakeAzure, incident


def setup():
    tid = make_tenant("Ingest SOC")
    cust = make_organization(tid, "Banca Orizzonte")
    return tid, cust, make_connector(tid, cust)


def q(sql: str, *args):
    with owner_conn() as c:
        return c.execute(sql, args).fetchall()


async def no_sleep(_s):
    return None


async def run(cid, fake):
    # Retries in the runner sleep for real; keep tests fast with a transport that never needs them.
    return await runner.run_fetch(cid, job_id="test", transport=fake.transport())


async def test_first_run_imports_and_saves_cursor():
    _, _, cid = setup()
    fake = FakeAzure([incident("a1", 1, modified_ago=30), incident("a2", 2, modified_ago=20),
                      incident("a3", 3, modified_ago=10, severity="Medium")])
    out = await run(cid, fake)
    assert out.status == "succeeded" and out.result.created == 3
    rows = q("SELECT external_id, severity, state, external_ref FROM alarms ORDER BY external_ref")
    assert [(e, sev, ref) for e, sev, _, ref in rows] == [("a1", "high", "#1"), ("a2", "high", "#2"), ("a3", "medium", "#3")]
    # The three repeat one detection on the same entities: one is new, the others in its series.
    states = q("SELECT state, duplicate_of IS NOT NULL FROM alarms")
    assert sorted(states) == [("in_series", True), ("in_series", True), ("new", False)]
    assert q("SELECT count(*) FROM alarm_entities")[0][0] == 12
    assert q("SELECT count(*) FROM journal_entries WHERE type = 'ingestion'")[0][0] == 3
    cursor, health = q("SELECT cursor, health FROM connector_state WHERE connector_id = %s", cid)[0]
    assert cursor == fake.incidents[2]["properties"]["lastModifiedTimeUtc"] and health == "healthy"
    run_row = q("SELECT status, fetched, created, http_calls FROM connector_runs")[0]
    assert run_row[:3] == ("succeeded", 3, 3) and run_row[3] >= 5


async def test_rerun_is_idempotent_and_updates_only_newer():
    _, _, cid = setup()
    fake = FakeAzure([incident("a1", 1, modified_ago=30)])
    await run(cid, fake)
    out = await run(cid, fake)  # same data, inside the overlap window
    assert out.result.created == 0 and out.result.unchanged == 1
    assert q("SELECT count(*) FROM alarms")[0][0] == 1

    # The analyst works on it; then the source changes the incident.
    q("UPDATE alarms SET state = 'escalated', owner_id = NULL WHERE external_id = 'a1' RETURNING id")
    fake.incidents = [incident("a1", 1, modified_ago=1, status="Active", title="Impossible travel (updated)")]
    out = await run(cid, fake)
    assert out.result.updated == 1
    title, state, status, version = q("SELECT title, state, source_status, version FROM alarms")[0]
    assert title == "Impossible travel (updated)" and state == "escalated" and status == "Active" and version == 2
    events = [r[0] for r in q("SELECT details->>'event' FROM journal_entries ORDER BY created_at")]
    assert events == ["imported", "source_status"]


async def test_older_version_never_overwrites_newer():
    from app.ingestion.store import store_page

    _, _, cid = setup()
    fake = FakeAzure([incident("a1", 1, modified_ago=1, title="Newest")])
    await run(cid, fake)
    # Replay an older version of the same record directly through the store.
    from connectors.sentinel import PLUGIN

    from app.connectors.http import SourceHttp, new_client
    from app.core.db import session_scope
    from app.ingestion.store import PageResult, existing_for
    from app.models import Connector

    old = incident("a1", 1, modified_ago=60, title="Old")
    conn = PLUGIN.factory({}, {}, SourceHttp(client=new_client(), sleep=no_sleep))
    alarm = conn.normalize({**old, "_entities": []})
    async with session_scope("platform") as db:
        c = await db.get(Connector, cid)
        result = PageResult()
        await store_page(db, c, PLUGIN.default_severity_map, [alarm], await existing_for(db, cid, ["a1"]), None, result)
        await db.commit()
    assert result.unchanged == 1 and q("SELECT title FROM alarms")[0][0] == "Newest"


async def test_quarantine_and_filters():
    tid = make_tenant("Filter SOC")
    cust = make_organization(tid, "Energia Nord")
    cid = make_connector(tid, cust, min_severity="medium")
    bad = incident("bad", 9)
    bad["properties"]["severity"] = "Catastrophic"
    fake = FakeAzure([incident("low", 1, severity="Low"), incident("closed", 2, status="Closed"), bad,
                      incident("ok", 3, severity="High")])
    out = await run(cid, fake)
    assert out.status == "partial"
    assert (out.result.created, out.result.filtered, out.result.quarantined) == (1, 2, 1)
    assert q("SELECT external_id, error FROM ingest_quarantine")[0][0] == "bad"
    assert q("SELECT health FROM connector_state")[0][0] == "degraded"


async def test_auth_failure_marks_failing_and_opens_problem():
    _, _, cid = setup()
    fake = FakeAzure([])
    fake.token_status = 401
    out = await run(cid, fake)
    assert out.status == "failed"
    health, failures, code = q("SELECT health, consecutive_failures, last_error_code FROM connector_state")[0]
    assert (health, failures, code) == ("failing", 1, "auth_failed")
    assert q("SELECT error_code, http_status FROM connector_errors")[0] == ("auth_failed", 401)
    assert q("SELECT event, resolved_at FROM platform_events")[0] == ("connector.state.changed", None)

    fake.token_status = 200
    fake.incidents = [incident("a1", 1)]
    await run(cid, fake)
    assert q("SELECT health FROM connector_state")[0][0] == "healthy"
    assert q("SELECT resolved_at IS NOT NULL FROM platform_events")[0][0] is True


async def test_circuit_opens_after_repeated_failures(monkeypatch):
    monkeypatch.setattr(runner, "CIRCUIT_AFTER", 2)
    _, _, cid = setup()
    fake = FakeAzure([])
    fake.fail_list_with = [httpx.Response(400, json={"error": {"code": "BadRequest"}}) for _ in range(5)]
    await run(cid, fake)
    await run(cid, fake)
    assert q("SELECT circuit_open_until IS NOT NULL, health FROM connector_state")[0] == (True, "degraded")
    # The scheduler does not queue a connector with an open circuit.
    result = await enqueue_due()
    assert result["queued"] == 0


async def test_queue_deduplicates_jobs():
    from app.core.redis import get_redis

    _, _, cid = setup()
    r = get_redis()
    assert (await enqueue_due())["queued"] == 1
    assert (await enqueue_due())["queued"] == 0  # already queued
    await queue.ensure_group(r)
    resp = await r.xreadgroup(queue.GROUP, "t", {queue.STREAM: ">"}, count=5)
    assert len(resp[0][1]) == 1 and resp[0][1][0][1]["connector_id"] == str(cid)


async def test_disabled_connector_is_skipped():
    tid = make_tenant("Off SOC")
    cid = make_connector(tid, make_organization(tid, "Gamma"), enabled=False)
    out = await run(cid, FakeAzure([incident("a1", 1)]))
    assert out.status == "skipped" and q("SELECT count(*) FROM alarms")[0][0] == 0
