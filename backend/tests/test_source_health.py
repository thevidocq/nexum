"""The health of a source while things change under a run: a failing source stays failing until it works again, a source
turned off or deleted during its run."""

import asyncio
from datetime import UTC, datetime, timedelta

import httpx

from app.ingestion.schedule import check_stale
from tests.conftest import make_user, owner_conn, sign_in
from tests.sentinel_fake import FakeAzure, incident
from tests.test_ingestion import q, run, setup

BAD = httpx.Response(400, json={"error": {"code": "BadRequest"}})


async def test_a_stale_source_that_fails_again_is_still_a_problem():
    """Its next run failing softly made it "degraded" and closed its problem, though it had not worked for hours."""
    _, _, cid = setup()
    fake = FakeAzure([incident("a1", 1)])
    await run(cid, fake)
    with owner_conn() as c:
        c.execute("UPDATE connector_state SET last_success_at = %s", (datetime.now(UTC) - timedelta(hours=3),))
        c.execute("UPDATE connectors SET updated_at = %s", (datetime.now(UTC) - timedelta(hours=4),))
        c.execute("UPDATE organizations SET updated_at = now() - interval '4 hours'")
        c.execute("UPDATE tenants SET updated_at = now() - interval '4 hours'")
    assert (await check_stale())["stale"] == 1
    fake.fail_list_with = [BAD]
    assert (await run(cid, fake)).status == "failed"
    assert q("SELECT health, last_error_code FROM connector_state")[0][0] == "failing"
    assert q("SELECT count(*) FROM platform_events WHERE resolved_at IS NULL")[0][0] == 1
    assert (await run(cid, fake)).status == "succeeded"
    assert q("SELECT health FROM connector_state")[0][0] == "healthy"
    assert q("SELECT count(*) FROM platform_events WHERE resolved_at IS NULL")[0][0] == 0


class _Changes(FakeAzure):
    """Runs an SQL statement when the source is asked for its incidents."""

    def __init__(self, incidents, sql: str):
        super().__init__(incidents, page_size=1)
        self.sql = sql

    def handler(self, request):
        if request.url.path.endswith("/incidents") and self.sql:
            with owner_conn() as c:
                c.execute(self.sql)
            self.sql = ""
        return super().handler(request)


OFF = "UPDATE connectors SET enabled = false; UPDATE connector_state SET health = 'disabled'"


async def test_a_source_turned_off_during_its_run_opens_no_problem():
    _, _, cid = setup()
    fake = _Changes([], OFF)
    fake.fail_list_with = [httpx.Response(401, json={"error": {"code": "Unauthorized"}}) for _ in range(5)]
    assert (await run(cid, fake)).status == "failed"
    assert q("SELECT health FROM connector_state")[0][0] == "disabled"
    assert q("SELECT count(*) FROM platform_events WHERE resolved_at IS NULL")[0][0] == 0


async def test_a_source_turned_off_during_its_run_is_read_no_further():
    _, _, cid = setup()
    out = await run(cid, _Changes([incident(f"a{n}", n, modified_ago=9 - n) for n in range(4)], OFF))
    assert out.result.created == 1  # the page asked for when it was turned off
    assert q("SELECT health FROM connector_state")[0][0] == "disabled"


async def test_a_source_deleted_during_its_run_ends_it():
    _, _, cid = setup()
    out = await run(cid, _Changes([], "DELETE FROM connectors"))
    assert out.result.created == 0


async def test_a_source_deleted_while_its_first_alarms_arrive(client):
    tid, _, cid = setup()
    make_user("boss@ingest.test", "tenant_admin", tid)
    await sign_in(client, "boss@ingest.test")
    with owner_conn() as c:
        with c.transaction():  # the import's page, not committed yet when the deletion looks for alarms
            org = c.execute("SELECT organization_id FROM connectors").fetchone()[0]
            c.execute("INSERT INTO alarms (id, tenant_id, organization_id, connector_id, source_type, external_id, title, "
                      "severity, source_severity, mitre_tactics, mitre_techniques, products, state, source_updated_at, "
                      "content_hash, version) VALUES (gen_random_uuid(), %s, %s, %s, 'sentinel', 'x', 'T', 'high', 'High', "
                      "'{}', '{}', '{}', 'new', now(), 'h', 1)", (tid, org, cid))
            deletion = asyncio.create_task(client.delete(f"/api/v1/connectors/{cid}"))
            await asyncio.wait([deletion], timeout=0.7)
    r = await deletion
    assert (r.status_code, r.json()["error"]["code"]) == (409, "connector_has_alarms")
