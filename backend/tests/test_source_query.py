"""Queries on an alarm's source: the KQL read-only guard, the simulator's query API, the organization's limits,
held queries and the audit record."""

from datetime import timedelta

import httpx
import pytest
from connectors.sentinel import kql_tables
from simulator import engine, state

from app.ai import settings as ai_settings
from app.connectors.base import InvalidQuery
from app.core.db import session_scope
from app.ingestion import runner
from app.investigation.source_query import check_limits, run_query
from app.models import Alarm
from app.services.context import system_actor
from tests.test_simulator import q, simulator  # noqa: F401  (fixture)


def test_kql_guard_allows_reads_of_own_tables_only():
    assert kql_tables("SigninLogs | where ResultType != 0 | take 10") == ["SigninLogs"]
    assert kql_tables("// comment\nSigninLogs\n| join kind=inner (DeviceLogonEvents) on AccountName") == [
        "DeviceLogonEvents", "SigninLogs"]
    assert kql_tables("union SigninLogs, OfficeActivity | count") == ["OfficeActivity", "SigninLogs"]
    assert kql_tables("SigninLogs") == ["SigninLogs"] and kql_tables("SigninLogs\n\n| take 5") == ["SigninLogs"]
    with pytest.raises(InvalidQuery, match="Not a KQL query"):  # the reason the model reads: the language
        kql_tables("SELECT TimeGenerated, RemoteIP FROM DeviceLogonEvents")
    for bad in (".drop table SigninLogs", "SigninLogs | evaluate bag_unpack(x)",
                "externaldata(x:string) [@'https://evil'] | take 1", "workspace('other').SigninLogs",
                "let x = 1; SigninLogs", "print 1", "",
                "SELECT TimeGenerated, DeviceName FROM DeviceLogonEvents WHERE RemoteIP = '10.20.94.223'",
                "select * from SigninLogs", "SigninLogs where ResultType != 0"):
        with pytest.raises(InvalidQuery):
            kql_tables(bad)


def test_limits():
    limits = ai_settings.DEFAULTS["queries"]
    now = engine.now()
    assert check_limits(["SigninLogs"], now - timedelta(hours=24), now, 0, limits) is None
    assert check_limits(["SigninLogs"], now - timedelta(days=30), now, 0, limits) == "window_too_long"
    assert check_limits(["SigninLogs"], now - timedelta(hours=1), now, 20, limits) == "query_budget_spent"
    strict = {**limits, "allowed_tables": ["SigninLogs"]}
    assert check_limits(["SigninLogs", "OfficeActivity"], now - timedelta(hours=1), now, 0, strict) == "table_not_allowed"


async def test_simulator_query_api(simulator):  # noqa: F811
    state.start("mssp-demo")
    async with httpx.AsyncClient(transport=simulator, base_url="http://simulator:8090") as c:
        path = "/sentinel/loganalytics/v1/workspaces/bo-sentinel/query"
        body = {"query": "SigninLogs | summarize count() by ResultType", "timespan": "P7D"}
        assert (await c.post(path, json=body)).status_code == 401
        auth = {"Authorization": "Bearer sim-token"}
        ok = (await c.post(path, json=body, headers=auth)).json()
        table = ok["tables"][0]
        assert [col["name"] for col in table["columns"]] == ["ResultType", "count_"] and table["rows"]
        bad = await c.post(path, json={"query": "SigninLogs | mv-expand x", "timespan": "P1D"}, headers=auth)
        assert bad.status_code == 400 and bad.json()["error"]["code"] == "BadArgumentError"


async def test_query_through_the_connector_with_limits_and_audit(simulator):  # noqa: F811
    from app.sim import service as sim
    await sim.load("mssp-demo")
    cid = q("SELECT id FROM connectors WHERE name = 'BO-SENTINEL'")[0][0]
    await runner.run_fetch(cid, job_id="test", transport=simulator)
    tenant_id, alarm_id = q("SELECT tenant_id, id FROM alarms WHERE connector_id = %s LIMIT 1", cid)[0]
    now = engine.now()
    async with session_scope("tenant", tenant_id) as db:
        alarm = await db.get(Alarm, alarm_id)
        actor = system_actor()
        out = await run_query(db, actor, alarm, "SigninLogs | where ResultType != '0'", now - timedelta(days=2), now,
                              transport=simulator)
        assert out.status == "ok", out
        assert out.tables == ["SigninLogs"] and "UserPrincipalName" in out.result.columns

        held = await run_query(db, actor, alarm, "SigninLogs", now - timedelta(days=30), now, transport=simulator)
        assert held.status == "held" and held.reason == "window_too_long" and held.result is None
        approved = await run_query(db, actor, alarm, "SigninLogs | take 3", now - timedelta(days=30), now,
                                   approved=True, transport=simulator)
        assert approved.status == "ok" and len(approved.result.rows) <= 3

        refused = await run_query(db, actor, alarm, ".drop table SigninLogs", now - timedelta(hours=1), now,
                                  transport=simulator)
        assert refused.status == "refused" and refused.reason == "query_invalid"
        # A period that counts from now is refused before the source is asked, whatever the window.
        relative = await run_query(db, actor, alarm, "SigninLogs | where TimeGenerated > ago(4h)",
                                   now - timedelta(hours=1), now, transport=simulator)
        assert relative.status == "refused" and relative.reason == "relative_time"
        assert "ago()" in relative.message and "`start` and `end`" in relative.message
        failed = await run_query(db, actor, alarm, "SigninLogs | mv-expand x", now - timedelta(hours=1), now,
                                 transport=simulator)
        assert failed.status == "failed"
        await db.commit()
    audits = q("SELECT changes->>'approved' FROM audit_log WHERE action = 'source.query.run' ORDER BY id")
    assert audits == [("false",), ("true",)]


async def test_row_cap_marks_truncation(simulator):  # noqa: F811
    from connectors.sentinel import PLUGIN

    from app.connectors.http import SourceHttp, new_client
    state.start("mssp-demo")
    endpoints = {n: f"http://simulator:8090/sentinel/{n}" for n in PLUGIN.endpoints}
    conn = PLUGIN.factory({"cloud": "public", "tenant_id": "t", "client_id": "c", "subscription_id": "s",
                           "resource_group": "r", "workspace_name": "bo-sentinel"}, {"client_secret": "x"},
                          SourceHttp(client=new_client(simulator)), endpoints)
    now = engine.now()
    res = await conn.query("DeviceLogonEvents", now - timedelta(days=7), now, 5)
    assert len(res.rows) == 5 and res.truncated and res.open_url is None
