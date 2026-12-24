"""The review's last points: an unhandled error answered with the request id, a bad record quarantined once,
stale and abandoned connectors, the field named in a settings error."""

import uuid

from app.core.db import session_scope
from app.ingestion.schedule import check_stale, close_abandoned_runs
from app.ingestion.store import quarantine
from app.models import Connector
from tests.conftest import make_connector, make_organization, make_tenant, owner_conn, sign_in
from tests.test_ai import world

H = {"X-Requested-With": "nexum"}


async def test_an_unhandled_error_is_answered_with_its_request_id(client):
    from app.main import app

    async def boom() -> None:
        raise RuntimeError("defect")
    app.add_api_route("/api/v1/_boom", boom)
    try:
        r = await client.get("/api/v1/_boom")
    finally:
        app.router.routes.pop()
    assert r.status_code == 500 and r.json()["error"]["code"] == "internal_error"
    assert r.headers["x-request-id"] == r.json()["error"]["request_id"]


async def test_a_bad_record_is_quarantined_once(client):
    tid = make_tenant("Acme SOC")
    org = make_organization(tid, "Bo")
    cid = make_connector(tid, org)
    async with session_scope("tenant", tid) as db:
        connector = await db.get(Connector, cid)
        first = await quarantine(db, connector, None, None, "no time", {"title": "x"})
        again = await quarantine(db, connector, None, None, "no time", {"title": "x"})
        other = await quarantine(db, connector, None, "INC-1", "bad", {"title": "y"})
        await db.commit()
    assert (first, again, other) == (True, False, True)
    with owner_conn() as c:
        rows = c.execute("SELECT occurrences FROM ingest_quarantine WHERE connector_id = %s ORDER BY occurrences",
                         (cid,)).fetchall()
    assert [r[0] for r in rows] == [1, 2]


async def test_a_connector_without_success_for_three_intervals_is_failing(client):
    tid = make_tenant("Acme SOC")
    org = make_organization(tid, "Bo")
    stale, fresh = make_connector(tid, org, "OLD"), make_connector(tid, org, "NEW")
    with owner_conn() as c:
        c.execute("UPDATE connectors SET updated_at = now() - interval '2 hours' WHERE id = %s", (stale,))
        c.execute("UPDATE organizations SET updated_at = now() - interval '2 hours'")
        c.execute("UPDATE tenants SET updated_at = now() - interval '2 hours'")
        c.execute("UPDATE connector_state SET health = 'healthy', last_success_at = now() - interval '1 hour' "
                  "WHERE connector_id = %s", (stale,))
    assert (await check_stale())["stale"] == 1
    assert (await check_stale())["stale"] == 0  # once
    with owner_conn() as c:
        health = dict(c.execute("SELECT connector_id, health FROM connector_state").fetchall())
        events = c.execute("SELECT count(*) FROM platform_events WHERE component = %s AND resolved_at IS NULL",
                           (f"connector:{stale}",)).fetchall()[0][0]
    assert health[stale] == "failing" and health[fresh] != "failing" and events == 1


async def test_an_abandoned_run_counts_as_a_failure(client):
    tid = make_tenant("Acme SOC")
    org = make_organization(tid, "Bo")
    cid = make_connector(tid, org)
    with owner_conn() as c:
        c.execute("INSERT INTO connector_runs (id, tenant_id, connector_id, job_id, kind, status, started_at, fetched, "
                  "created, updated, unchanged, filtered, quarantined, http_calls, rate_limited, retries) "
                  "VALUES (%s, %s, %s, 'j', 'fetch', 'running', now() - interval '1 hour', 0,0,0,0,0,0,0,0,0)",
                  (uuid.uuid4(), tid, cid))
    assert (await close_abandoned_runs())["closed"] == 1
    with owner_conn() as c:
        [(n, code)] = c.execute("SELECT consecutive_failures, last_error_code FROM connector_state "
                                "WHERE connector_id = %s", (cid,)).fetchall()
    assert n == 1 and code == "abandoned"


async def test_a_settings_error_names_its_section_and_field(client):
    world()
    await sign_in(client, "admin@acme.test")
    t = (await client.get("/api/v1/ai/settings")).json()
    corr = {**t["effective"]["correlation"], "grouping": True, "group_entities": []}
    r = await client.patch("/api/v1/ai/settings", headers=H, json={"version": t["version"],
                                                                    "sections": {"correlation": corr}})
    assert r.json()["error"]["details"] == {"section": "correlation", "field": "group_entities"}
